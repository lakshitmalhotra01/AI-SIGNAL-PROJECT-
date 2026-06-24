import pytest
from backend.schemas.intent import IntentModel
from backend.schemas.architecture import ArchitectureModel
from backend.schemas.db_schema import DBSchema, TableSchema, ColumnSchema
from backend.schemas.api_schema import APISchema, EndpointSchema, DBOperationSchema
from backend.schemas.ui_schema import UISchema, PageSchema, UIComponentSchema
from backend.schemas.auth_schema import AuthSchema, RoleSchema, GatedRuleSchema
from backend.schemas.app_config import AppConfigModel
from backend.pipeline.stage4_validate import validate_app_config

@pytest.fixture
def base_valid_config() -> AppConfigModel:
    intent = IntentModel(
        raw_prompt="Mock CRM with Admin",
        app_goal="Mock app",
        entities=["Contact"],
        explicit_features=["login"],
        implied_features=["session"],
        confidence=1.0
    )
    arch = ArchitectureModel(
        entities=[],
        relationships=[],
        roles=["Admin", "User"],
        user_flows=[]
    )
    db = DBSchema(tables=[
        TableSchema(
            name="contacts",
            columns=[
                ColumnSchema(name="id", type="INTEGER", primary_key=True),
                ColumnSchema(name="name", type="VARCHAR", nullable=False)
            ]
        )
    ])
    api = APISchema(endpoints=[
        EndpointSchema(
            path="/api/contacts",
            method="GET",
            description="List contacts",
            db_operations=[DBOperationSchema(table="contacts", operation="select")],
            required_roles=["User"]
        )
    ])
    ui = UISchema(pages=[
        PageSchema(
            name="Dashboard",
            route="/",
            components=[
                UIComponentSchema(
                    id="contacts-list",
                    type="table",
                    title="Contacts",
                    api_call="/api/contacts",
                    api_method="GET",
                    props={"headers": ["ID", "Name"], "fields": ["id", "name"]}
                )
            ],
            required_roles=["User"]
        )
    ])
    auth = AuthSchema(
        roles=[
            RoleSchema(name="Admin", permissions=["*"]),
            RoleSchema(name="User", permissions=["read"])
        ],
        gated_rules=[
            GatedRuleSchema(resource="/api/contacts", allowed_roles=["User"])
        ]
    )
    return AppConfigModel(
        app_name="TestApp",
        intent=intent,
        architecture=arch,
        db=db,
        api=api,
        ui=ui,
        auth=auth
    )

def test_valid_config_passes(base_valid_config):
    report = validate_app_config(base_valid_config)
    assert report.is_valid is True
    assert len(report.errors) == 0

def test_invalid_api_call_detected(base_valid_config):
    # Introduce invalid api route in UI page component
    base_valid_config.ui.pages[0].components[0].api_call = "/api/unknown_route"
    
    report = validate_app_config(base_valid_config)
    assert report.is_valid is False
    assert len(report.errors) > 0
    assert any("calls undefined API endpoint" in err.message for err in report.errors)

def test_invalid_db_table_detected(base_valid_config):
    # Introduce invalid table name in API endpoint db operation
    base_valid_config.api.endpoints[0].db_operations[0].table = "missing_table"
    
    report = validate_app_config(base_valid_config)
    assert report.is_valid is False
    assert len(report.errors) > 0
    assert any("references undefined table" in err.message for err in report.errors)

def test_undefined_role_detected(base_valid_config):
    # Reference undefined role 'SuperAdmin' in UI page
    base_valid_config.ui.pages[0].required_roles.append("SuperAdmin")
    
    report = validate_app_config(base_valid_config)
    assert report.is_valid is False
    assert len(report.errors) > 0
    assert any("references undefined role" in err.message for err in report.errors)
