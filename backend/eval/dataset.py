from typing import List, Dict, Any
from pydantic import BaseModel

class EvalPrompt(BaseModel):
    id: str
    category: str  # "real_world" or "edge_case"
    prompt: str
    description: str

DATASET: List[EvalPrompt] = [
    # 10 Real World Prompts
    EvalPrompt(
        id="real-1",
        category="real_world",
        prompt="Build a CRM with login, contacts, dashboard, role-based access, and premium plan with payments. Admins can see analytics.",
        description="Standard CRM with roles (Admin, User, Premium) and gated analytics page."
    ),
    EvalPrompt(
        id="real-2",
        category="real_world",
        prompt="Build an e-commerce storefront with products, shopping cart, checkout form, order history, and guest vs customer accounts.",
        description="E-commerce portal with product list and checkout flow."
    ),
    EvalPrompt(
        id="real-3",
        category="real_world",
        prompt="Build a hotel booking system where users search rooms, check availability, book rooms, and owners manage room listings.",
        description="Booking database with search filtering and host management features."
    ),
    EvalPrompt(
        id="real-4",
        category="real_world",
        prompt="Build a blog platform where writers create articles, users add comments and likes, and admins approve published content.",
        description="Publishing workflow with role gating and comments relation."
    ),
    EvalPrompt(
        id="real-5",
        category="real_world",
        prompt="Warehouse inventory tracker. Staff scans items in/out. Managers view stock level alerts and manage supplier directories.",
        description="Enterprise utility with inventory levels tracking and managers alert systems."
    ),
    EvalPrompt(
        id="real-6",
        category="real_world",
        prompt="IT support desk. Employees file tickets. Agents assign, update status, and resolve them. Managers view SLA metrics.",
        description="Ticket tracking workflow with ticket state transitions."
    ),
    EvalPrompt(
        id="real-7",
        category="real_world",
        prompt="Microblogging site. Users follow others, post 280-character status updates, upload profile, and view timeline feed.",
        description="Social app with self-referential user relationships (followers/following)."
    ),
    EvalPrompt(
        id="real-8",
        category="real_world",
        prompt="Learning platform (LMS). Teachers create courses and lessons. Students enroll, view lessons, and submit quiz scores.",
        description="Educational app with curriculum relations and enrollments tracking."
    ),
    EvalPrompt(
        id="real-9",
        category="real_world",
        prompt="Personal finance expense tracker. Users input expenses by category, view monthly charts, and set budget limits.",
        description="Financial tool with category relations and budget alerts."
    ),
    EvalPrompt(
        id="real-10",
        category="real_world",
        prompt="Multi-tenant SaaS dashboard. Tenant admins view billing status, invite members, and configure integrations.",
        description="Multi-tenant architecture simulation with team member controls."
    ),
    
    # 10 Edge Case Prompts
    EvalPrompt(
        id="edge-1",
        category="edge_case",
        prompt="build me an app",
        description="Ultra-vague prompt with no features, entities, or goals specified."
    ),
    EvalPrompt(
        id="edge-2",
        category="edge_case",
        prompt="a website for my store",
        description="Vague e-commerce request missing database structures and payment details."
    ),
    EvalPrompt(
        id="edge-3",
        category="edge_case",
        prompt="simple task tracker",
        description="Vague task manager missing user models and assignment definitions."
    ),
    EvalPrompt(
        id="edge-4",
        category="edge_case",
        prompt="Free app but gate everything behind premium payments. Anyone can view all content but only premium can see it.",
        description="Conflicting: Publicly visible content that is simultaneously premium-only."
    ),
    EvalPrompt(
        id="edge-5",
        category="edge_case",
        prompt="Create a dashboard where admin can modify invoices, but admin is denied access to invoices page.",
        description="Conflicting: User permission granted on write operations but denied at the UI view level."
    ),
    EvalPrompt(
        id="edge-6",
        category="edge_case",
        prompt="Create a blog where comments can be posted, but explicitly guarantee there is no comment entity or DB table.",
        description="Conflicting: Feature requires comment storage, but model generation is prohibited from defining it."
    ),
    EvalPrompt(
        id="edge-7",
        category="edge_case",
        prompt="CRM contacts system. Admins have access to edit but we don't specify any auth structure, logins, or roles.",
        description="Incomplete: Access rules are described, but the underlying role/user database is missing."
    ),
    EvalPrompt(
        id="edge-8",
        category="edge_case",
        prompt="E-commerce dashboard that views orders. DB schema must not define any orders table.",
        description="Incomplete: API endpoint query references an omitted relational table."
    ),
    EvalPrompt(
        id="edge-9",
        category="edge_case",
        prompt="User dashboard showing task list, but database has no task columns defined.",
        description="Incomplete: Frontend UI component references fields missing in the database entity."
    ),
    EvalPrompt(
        id="edge-10",
        category="edge_case",
        prompt="Only premium users can view analytics, but standard users are required to view the analytics dashboard.",
        description="Contradictory: Role gating logic is mutually exclusive with system walkthrough flows."
    )
]
