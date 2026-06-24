import logging
from typing import List, Dict, Any
from pydantic import BaseModel, Field
from backend.schemas.app_config import AppConfigModel

logger = logging.getLogger("app_compiler.stage4")

class ValidationError(BaseModel):
    category: str = Field(..., description="Type of error: syntactic, structural, referential, semantic.")
    path: str = Field(..., description="JSON-path-like pointer to the error (e.g., 'ui.pages[0].components[1]').")
    message: str = Field(..., description="Clear explanation of the validation failure.")
    context: str = Field(..., description="The value or context that failed validation.")

class GraphNode(BaseModel):
    id: str
    type: str  # page, component, endpoint, table, role
    label: str

class GraphEdge(BaseModel):
    source: str
    target: str
    type: str  # contains, calls, accesses, modifies

class ValidationReport(BaseModel):
    is_valid: bool
    errors: List[ValidationError]
    graph_nodes: List[GraphNode] = Field(default_factory=list)
    graph_edges: List[GraphEdge] = Field(default_factory=list)

def validate_app_config(config: AppConfigModel) -> ValidationReport:
    logger.info("Running Stage 4 Validation Engine...")
    errors: List[ValidationError] = []
    
    # 1. Syntactic/Structural
    # Note: Pydantic structural validation is already done when creating AppConfigModel.
    # If we got here, it's structurally valid according to Pydantic schemas.
    
    # Collect defined entities/tables, endpoints, and roles for referential checking
    db_tables = {t.name: t for t in config.db.tables}
    api_endpoints = {(e.path, e.method): e for e in config.api.endpoints}
    api_paths = {e.path for e in config.api.endpoints}
    auth_roles = {r.name: r for r in config.auth.roles}
    
    # Track nodes & edges for consistency graph
    nodes: Dict[str, GraphNode] = {}
    edges: List[GraphEdge] = []
    
    def add_node(nid: str, ntype: str, label: str):
        if nid not in nodes:
            nodes[nid] = GraphNode(id=nid, type=ntype, label=label)
            
    def add_edge(source: str, target: str, etype: str):
        edges.append(GraphEdge(source=source, target=target, type=etype))

    # Add roles to graph
    for rname in auth_roles.keys():
        add_node(f"role:{rname}", "role", rname)

    # Add tables to graph
    for tname in db_tables.keys():
        add_node(f"table:{tname}", "table", tname)

    # 2. Referential Checks
    
    # A. Validate DB Schema foreign keys
    for table_idx, table in enumerate(config.db.tables):
        for col_idx, col in enumerate(table.columns):
            if col.foreign_key:
                fk_parts = col.foreign_key.split(".")
                if len(fk_parts) != 2:
                    errors.append(ValidationError(
                        category="referential",
                        path=f"db.tables[{table_idx}].columns[{col_idx}]",
                        message=f"Invalid foreign key format: '{col.foreign_key}'. Expected 'table.column'.",
                        context=col.foreign_key
                    ))
                else:
                    target_table, target_col = fk_parts[0], fk_parts[1]
                    if target_table not in db_tables:
                        errors.append(ValidationError(
                            category="referential",
                            path=f"db.tables[{table_idx}].columns[{col_idx}]",
                            message=f"Foreign key points to non-existent table '{target_table}'.",
                            context=col.foreign_key
                        ))
                    elif target_col not in [c.name for c in db_tables[target_table].columns]:
                        errors.append(ValidationError(
                            category="referential",
                            path=f"db.tables[{table_idx}].columns[{col_idx}]",
                            message=f"Foreign key points to non-existent column '{target_col}' in table '{target_table}'.",
                            context=col.foreign_key
                        ))
                    else:
                        add_edge(f"table:{table.name}", f"table:{target_table}", "references")

    # B. Validate API Schema endpoints mapping to DB
    for ep_idx, ep in enumerate(config.api.endpoints):
        ep_id = f"endpoint:{ep.method}:{ep.path}"
        add_node(ep_id, "endpoint", f"{ep.method} {ep.path}")
        
        # Check required roles exist
        for role_idx, role in enumerate(ep.required_roles):
            if role not in auth_roles:
                errors.append(ValidationError(
                    category="referential",
                    path=f"api.endpoints[{ep_idx}].required_roles[{role_idx}]",
                    message=f"API endpoint references undefined role: '{role}'.",
                    context=role
                ))
            else:
                add_edge(f"role:{role}", ep_id, "accesses")
                
        # Check DB operations reference valid tables
        for op_idx, op in enumerate(ep.db_operations):
            if op.table not in db_tables:
                errors.append(ValidationError(
                    category="referential",
                    path=f"api.endpoints[{ep_idx}].db_operations[{op_idx}]",
                    message=f"API endpoint DB operation references undefined table: '{op.table}'.",
                    context=op.table
                ))
            else:
                add_edge(ep_id, f"table:{op.table}", "modifies" if op.operation != "select" else "queries")

    # C. Validate UI Schema mapping to API & Auth
    for page_idx, page in enumerate(config.ui.pages):
        page_id = f"page:{page.route}"
        add_node(page_id, "page", page.name)
        
        # Check page roles exist
        for role_idx, role in enumerate(page.required_roles):
            if role not in auth_roles:
                errors.append(ValidationError(
                    category="referential",
                    path=f"ui.pages[{page_idx}].required_roles[{role_idx}]",
                    message=f"UI Page references undefined role: '{role}'.",
                    context=role
                ))
            else:
                add_edge(f"role:{role}", page_id, "accesses")

        # Check page components mapping to API
        for comp_idx, comp in enumerate(page.components):
            comp_id = f"component:{page.route}:{comp.id}"
            add_node(comp_id, "component", comp.title)
            add_edge(page_id, comp_id, "contains")
            
            if comp.api_call:
                # API Call exists referential check
                # Try exact path match first
                match_method = comp.api_method or "GET"
                
                # Check for path parameter wildcards like /api/contacts/{id}
                matched_endpoint = None
                for (ep_path, ep_method), ep_obj in api_endpoints.items():
                    if ep_method == match_method:
                        # Simple match: check if path prefix matches before parameter braces
                        # e.g., /api/contacts/{id} vs /api/contacts
                        # Or convert both to matching regex. For now: exact or path parameters normalization
                        norm_ep = ep_path.split("/{")[0]
                        norm_comp = comp.api_call.split("/{")[0]
                        if norm_ep == norm_comp:
                            matched_endpoint = ep_obj
                            break
                
                if not matched_endpoint:
                    errors.append(ValidationError(
                        category="referential",
                        path=f"ui.pages[{page_idx}].components[{comp_idx}]",
                        message=f"Component '{comp.id}' calls undefined API endpoint: {match_method} {comp.api_call}",
                        context=f"{match_method} {comp.api_call}"
                    ))
                else:
                    add_edge(comp_id, f"endpoint:{matched_endpoint.method}:{matched_endpoint.path}", "calls")

    # 3. Semantic Validation (Logical Consistency)
    # A. Check for Gated Rules referencing non-existent roles
    for gr_idx, rule in enumerate(config.auth.gated_rules):
        for role_idx, role in enumerate(rule.allowed_roles):
            if role not in auth_roles:
                errors.append(ValidationError(
                    category="semantic",
                    path=f"auth.gated_rules[{gr_idx}].allowed_roles[{role_idx}]",
                    message=f"Auth Gated Rule references undefined role: '{role}'.",
                    context=role
                ))
        
        # Verify Gated Resource is a valid API path or UI Page Route
        resource_valid = False
        if rule.resource in api_paths or rule.resource in [p.route for p in config.ui.pages]:
            resource_valid = True
        else:
            # Check for parameterized resource matches
            for p in config.ui.pages:
                if p.route.split("/{")[0] == rule.resource.split("/{")[0]:
                    resource_valid = True
                    break
            for ep_path in api_paths:
                if ep_path.split("/{")[0] == rule.resource.split("/{")[0]:
                    resource_valid = True
                    break
                    
        if not resource_valid:
            errors.append(ValidationError(
                category="semantic",
                path=f"auth.gated_rules[{gr_idx}]",
                message=f"Auth Gated Rule resource '{rule.resource}' does not match any API path or UI route.",
                context=rule.resource
            ))

    # B. Security leakage check: If UI Page is restricted to role X, but contains a component
    # calling API endpoint with required role Y, where X does not possess role Y or Y is less restricted?
    # Actually, let's keep it simple: warn/fail if an endpoint is public (no roles) but references database tables that should be gated, 
    # or if a page requires Admin but calls an endpoint requiring SuperAdmin (this is a discrepancy).
    for page_idx, page in enumerate(config.ui.pages):
        for comp_idx, comp in enumerate(page.components):
            if comp.api_call:
                # Find matching API endpoint
                for (ep_path, ep_method), ep_obj in api_endpoints.items():
                    norm_ep = ep_path.split("/{")[0]
                    norm_comp = comp.api_call.split("/{")[0]
                    if norm_ep == norm_comp and ep_method == (comp.api_method or "GET"):
                        # If page is gated by roles, but API endpoint is gated by a role NOT in the page's allowed roles, flag it.
                        if page.required_roles and ep_obj.required_roles:
                            # If no roles overlap, then a user who can see the page will get API errors. That is a semantic bug.
                            overlap = set(page.required_roles).intersection(set(ep_obj.required_roles))
                            if not overlap:
                                errors.append(ValidationError(
                                    category="semantic",
                                    path=f"ui.pages[{page_idx}].components[{comp_idx}]",
                                    message=(
                                        f"Access mismatch: Page '{page.name}' requires roles {page.required_roles}, "
                                        f"but its component '{comp.id}' calls API '{ep_obj.path}' which requires roles {ep_obj.required_roles}. No overlapping roles."
                                    ),
                                    context=f"Page roles: {page.required_roles}, API roles: {ep_obj.required_roles}"
                                ))

    is_valid = len(errors) == 0
    report = ValidationReport(
        is_valid=is_valid,
        errors=errors,
        graph_nodes=list(nodes.values()),
        graph_edges=edges
    )
    
    if is_valid:
        logger.info("Validation successful! Config is healthy.")
    else:
        logger.warning(f"Validation failed with {len(errors)} error(s).")
        for err in errors:
            logger.warning(f"[{err.category.upper()}] at {err.path}: {err.message}")
            
    return report
