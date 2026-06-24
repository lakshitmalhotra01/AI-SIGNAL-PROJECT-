import pytest
from backend.schemas.intent import IntentModel
from backend.schemas.architecture import ArchitectureModel
from backend.schemas.db_schema import DBSchema, TableSchema, ColumnSchema
from backend.schemas.api_schema import APISchema, EndpointSchema, DBOperationSchema
from backend.schemas.ui_schema import UISchema, PageSchema, UIComponentSchema
from backend.schemas.auth_schema import AuthSchema, RoleSchema, GatedRuleSchema
from backend.schemas.app_config import AppConfigModel
from backend.pipeline.stage4_validate import validate_app_config
from backend.pipeline.stage5_repair import run_stage5

class MockLLMClient:
    def __init__(self):
        self.calls = []

    def generate(self, system_prompt, user_prompt, response_model, temperature=0.0):
        self.calls.append({
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "response_model": response_model
        })
        
        # Determine what mock object to return based on requested model
        if response_model == PageSchema:
            # We return a corrected page schema where the component points to '/api/contacts' instead of '/api/unknown'
            return PageSchema(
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
        elif response_model == TableSchema:
            return TableSchema(
                name="contacts",
                columns=[
                    ColumnSchema(name="id", type="INTEGER", primary_key=True),
                    ColumnSchema(name="name", type="VARCHAR", nullable=False)
                ]
            )
        return None

@pytest.fixture
def broken_ui_config() -> AppConfigModel:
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
                    api_call="/api/broken_api_route", # Broken API call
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
        gated_rules=[]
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

def test_repair_engine_success(broken_ui_config):
    # Ensure it starts as invalid
    report_before = validate_app_config(broken_ui_config)
    assert report_before.is_valid is False
    assert len(report_before.errors) == 1
    assert report_before.errors[0].path == "ui.pages[0].components[0]"
    
    # Run the repair engine
    mock_llm = MockLLMClient()
    repaired_config, diffs = run_stage5(broken_ui_config, report_before.errors, mock_llm)
    
    # Check that diff is logged
    assert len(diffs) == 1
    assert diffs[0].path == "ui.pages[0].components[0]"
    assert diffs[0].before["components"][0]["api_call"] == "/api/broken_api_route"
    assert diffs[0].after["components"][0]["api_call"] == "/api/contacts"
    
    # Ensure validation passes post-repair
    report_after = validate_app_config(repaired_config)
    assert report_after.is_valid is True
