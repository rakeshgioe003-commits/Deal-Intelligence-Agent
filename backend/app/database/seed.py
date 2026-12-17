from datetime import date, timedelta
from sqlalchemy.orm import Session

from app.models.entities import (
    Customer,
    Deal,
    DealMemory,
    FollowUp,
    Interaction,
    Objection,
    Recommendation,
    Stakeholder,
    User,
)
from app.services.deal_intelligence import recalculate_deal_risk
from app.services.memory_service import process_interaction_memory


def seed_initial_data(db: Session) -> None:
    """Populate realistic fictional demo deals, customers, interactions, and memories if DB is empty."""
    if db.query(User).count() == 0:
        db.add(
            User(
                name="Alex Rivera",
                email="alex.rivera@dealintel.ai",
                role="Senior Enterprise Account Executive",
                workspace_name="Enterprise Revenue Workspace",
                avatar_initials="AR",
            )
        )
        db.commit()

    if db.query(Deal).count() > 0:
        return

    today = date.today()
    d_minus = lambda days: (today - timedelta(days=days)).isoformat()
    d_plus = lambda days: (today + timedelta(days=days)).isoformat()

    customers_data = [
        {
            "name": "Priya Nair",
            "company_name": "ABC Technologies",
            "email": "priya.nair@abctech.example.com",
            "phone": "+1-415-555-0142",
            "industry": "Enterprise SaaS",
            "location": "San Francisco, CA",
            "preferences": "Prefers concise ROI comparisons and flexible quarterly billing options.",
            "notes": "Evaluating enterprise rollout for 120 sales reps across North America and India.",
        },
        {
            "name": "Marcus Vance",
            "company_name": "Vertex FinTech",
            "email": "mvance@vertexfintech.example.com",
            "phone": "+1-212-555-0188",
            "industry": "Financial Services",
            "location": "New York, NY",
            "preferences": "Requires SOC2 Type II compliance proof and CFO-ready TCO summary.",
            "notes": "Replacing legacy CRM reporting tools ahead of Q2 audit.",
        },
        {
            "name": "Elena Rostova",
            "company_name": "NovaHealth Systems",
            "email": "elena.r@novahealth.example.com",
            "phone": "+1-617-555-0193",
            "industry": "Healthcare Technology",
            "location": "Boston, MA",
            "preferences": "Values phased pilot onboarding with dedicated customer success.",
            "notes": "Strong clinical operations champion; IT security review underway.",
        },
        {
            "name": "David Kim",
            "company_name": "Crestline Manufacturing",
            "email": "dkim@crestlinemfg.example.com",
            "phone": "+1-312-555-0167",
            "industry": "Industrial Manufacturing",
            "location": "Chicago, IL",
            "preferences": "Annual consolidated invoicing with volume seat discounts.",
            "notes": "Successfully closed expansion after pilot demonstrated 28% faster deal cycles.",
        },
        {
            "name": "Sophia Chen",
            "company_name": "Solstice Retail Group",
            "email": "schen@solsticeretail.example.com",
            "phone": "+1-206-555-0115",
            "industry": "Omnichannel Retail",
            "location": "Seattle, WA",
            "preferences": "Heavy Slack & HubSpot integration requirement.",
            "notes": "Deal lost previously due to incumbent renewal lock-in and unaddressed feature gap.",
        },
        {
            "name": "Rohan Deshmukh",
            "company_name": "Meridian Cloud Logistics",
            "email": "rohan@meridianlogistics.example.com",
            "phone": "+91-80-5550-0129",
            "industry": "Supply Chain & Logistics",
            "location": "Bengaluru, India",
            "preferences": "Prefers WhatsApp/phone syncs and milestone-based annual ramp pricing.",
            "notes": "Fast-growing logistics team scaling from 40 to 90 account managers.",
        },
    ]

    customers: list[Customer] = []
    for c_data in customers_data:
        c = Customer(**c_data)
        db.add(c)
        customers.append(c)
    db.flush()

    deals_data = [
        {
            "name": "Enterprise Revenue Copilot Rollout",
            "customer_id": customers[0].id,
            "customer_name": customers[0].name,
            "company_name": customers[0].company_name,
            "customer_email": customers[0].email,
            "phone_number": customers[0].phone,
            "value": 145000.0,
            "stage": "Negotiation",
            "expected_closing_date": d_plus(18),
            "sales_rep": "Alex Rivera",
            "competitors": "Clari, Gong",
            "notes": "Active commercial negotiation; pricing flexibility and competitor value differentiation are key.",
        },
        {
            "name": "Compliance & Pipeline Intelligence Suite",
            "customer_id": customers[1].id,
            "customer_name": customers[1].name,
            "company_name": customers[1].company_name,
            "customer_email": customers[1].email,
            "phone_number": customers[1].phone,
            "value": 210000.0,
            "stage": "Proposal",
            "expected_closing_date": d_plus(28),
            "sales_rep": "Alex Rivera",
            "competitors": "Salesforce",
            "notes": "Waiting on CFO review and security architecture sign-off.",
        },
        {
            "name": "Clinical Sales Intelligence Pilot",
            "customer_id": customers[2].id,
            "customer_name": customers[2].name,
            "company_name": customers[2].company_name,
            "customer_email": customers[2].email,
            "phone_number": customers[2].phone,
            "value": 92000.0,
            "stage": "Qualification",
            "expected_closing_date": d_plus(42),
            "sales_rep": "Alex Rivera",
            "competitors": "HubSpot",
            "notes": "Discovery complete; technical workshop scheduled next week.",
        },
        {
            "name": "Global Sales Operations Expansion",
            "customer_id": customers[3].id,
            "customer_name": customers[3].name,
            "company_name": customers[3].company_name,
            "customer_email": customers[3].email,
            "phone_number": customers[3].phone,
            "value": 185000.0,
            "stage": "Closed Won",
            "expected_closing_date": d_minus(12),
            "sales_rep": "Alex Rivera",
            "competitors": "Clari",
            "notes": "Closed won after delivering phased pilot pricing and executive ROI business case.",
        },
        {
            "name": "Omnichannel Deal Desk Automation",
            "customer_id": customers[4].id,
            "customer_name": customers[4].name,
            "company_name": customers[4].company_name,
            "customer_email": customers[4].email,
            "phone_number": customers[4].phone,
            "value": 78000.0,
            "stage": "Closed Lost",
            "expected_closing_date": d_minus(24),
            "sales_rep": "Alex Rivera",
            "competitors": "HubSpot",
            "notes": "Lost to incumbent renewal; customer felt switching cost outweighed immediate value.",
        },
        {
            "name": "APAC Revenue Intelligence Platform",
            "customer_id": customers[5].id,
            "customer_name": customers[5].name,
            "company_name": customers[5].company_name,
            "customer_email": customers[5].email,
            "phone_number": customers[5].phone,
            "value": 115000.0,
            "stage": "Lead",
            "expected_closing_date": d_plus(55),
            "sales_rep": "Alex Rivera",
            "competitors": "Zoho",
            "notes": "Initial inbound lead from VP Sales requesting memory-driven rep coaching demo.",
        },
    ]

    deals: list[Deal] = []
    for d_data in deals_data:
        d = Deal(**d_data)
        db.add(d)
        deals.append(d)
    db.flush()

    # Stakeholders
    stakeholders = [
        Stakeholder(
            customer_id=customers[0].id, deal_id=deals[0].id,
            name="Priya Nair", role="VP of Revenue Operations", email=customers[0].email,
            influence_level="High", sentiment="Positive",
            concerns="Needs predictable ramp pricing that fits Q1 budget.",
            preferences="Prefers phased rollout metrics.",
        ),
        Stakeholder(
            customer_id=customers[0].id, deal_id=deals[0].id,
            name="Daniel Brooks", role="CFO", email="dbrooks@abctech.example.com",
            influence_level="High", sentiment="Cautious",
            concerns="Wants 6-month payback proof vs Clari.",
            preferences="Executive 1-page TCO summary.",
        ),
        Stakeholder(
            customer_id=customers[1].id, deal_id=deals[1].id,
            name="Marcus Vance", role="Head of Sales Strategy", email=customers[1].email,
            influence_level="High", sentiment="Positive",
            concerns="Migration timeline from Salesforce reports.",
            preferences="Weekly technical sync.",
        ),
        Stakeholder(
            customer_id=customers[2].id, deal_id=deals[2].id,
            name="Elena Rostova", role="Director of Commercial Ops", email=customers[2].email,
            influence_level="Medium", sentiment="Positive",
            concerns="HIPAA / SOC2 data boundary clarity.",
            preferences="Pilot with 15 reps first.",
        ),
        Stakeholder(
            customer_id=customers[3].id, deal_id=deals[3].id,
            name="David Kim", role="SVP Global Sales", email=customers[3].email,
            influence_level="High", sentiment="Positive",
            concerns="Resolved — approved annual rollout.",
            preferences="Quarterly business reviews.",
        ),
    ]
    db.add_all(stakeholders)

    # Interactions (sync_hindsight=False during initial seed so startup is instant even offline)
    interactions_seed = [
        (deals[0], "Meeting", d_minus(14),
         "The customer thinks our product is too expensive compared with a competitor.",
         "Priya mentioned Clari quoted 18% lower upfront licensing for Year 1, though they liked our persistent deal memory."),
        (deals[0], "Phone Call", d_minus(5),
         "The customer is interested but wants a flexible pricing model.",
         "Priya confirmed team enthusiasm and asked for a milestone-based quarterly pricing ramp for CFO Daniel Brooks."),
        (deals[1], "Meeting", d_minus(9),
         "Presented enterprise proposal; CFO requires management approval and SOC2 security review.",
         "Marcus noted Salesforce team pushed back on switching cost, need executive ROI justification."),
        (deals[1], "Email Summary", d_minus(3),
         "Shared SOC2 Type II report and security architecture whitepaper.",
         "IT security acknowledged receipt; awaiting CFO sign-off next Tuesday."),
        (deals[2], "Meeting", d_minus(7),
         "Completed discovery call; team wants a 30-day pilot with 15 reps and SSO integration.",
         "Elena emphasized HubSpot lacked deep objection tracking."),
        (deals[3], "Meeting", d_minus(40),
         "Customer initially pushed back on annual upfront cost compared with Clari.",
         "Offered phased 2-tier rollout with 90-day adoption checkpoint; worked well with CFO."),
        (deals[3], "Proposal Update", d_minus(15),
         "Customer approved phased pricing proposal and signed 2-year agreement.",
         "Executive ROI deck and pilot metrics closed the deal."),
        (deals[4], "Phone Call", d_minus(32),
         "Customer stated they need more time and are locked into HubSpot for another year.",
         "Did not resonate with generic product demo; failed to quantify switching ROI early."),
        (deals[5], "Email Summary", d_minus(2),
         "Inbound inquiry from Rohan asking how voice copilot and deal memory help ramp new reps.",
         "Scheduled intro discovery call for next week."),
    ]

    for deal_obj, itype, idate, summary, notes in interactions_seed:
        inter = Interaction(
            deal_id=deal_obj.id,
            customer_id=deal_obj.customer_id,
            interaction_type=itype,
            interaction_date=idate,
            summary=summary,
            raw_notes=notes,
            sentiment="Neutral",
        )
        db.add(inter)
        db.flush()
        process_interaction_memory(db, inter, deal_obj, sync_hindsight=False)

    # Extra winning/failed pattern memories on Closed Won & Closed Lost deals for Similar Deal Intelligence
    db.add_all([
        DealMemory(
            deal_id=deals[3].id,
            customer_id=deals[3].customer_id,
            memory_type="winning_strategy",
            title="Winning Approach: Phased Pilot Pricing",
            content="Offered 2-tier phased quarterly ramp with 90-day ROI checkpoint, overcoming Clari price discount.",
            tags="winning,pricing,clari",
            importance="High",
        ),
        DealMemory(
            deal_id=deals[4].id,
            customer_id=deals[4].customer_id,
            memory_type="failed_approach",
            title="Failed Approach: Generic Feature Demo",
            content="Led with broad feature walkthrough without quantifying switching ROI against incumbent HubSpot.",
            tags="failed,competitor,hubspot",
            importance="High",
        ),
    ])

    # Mark Closed Won objections as resolved with successful approach
    for obj in db.query(Objection).filter(Objection.deal_id == deals[3].id).all():
        obj.resolution_status = "Resolved"
        obj.previous_responses = "Presented 6-month TCO payback and phased 90-day pilot."
        obj.successful_approach = "Phased quarterly ramp pricing tied to adoption milestones."

    # Follow-ups
    followups = [
        FollowUp(
            deal_id=deals[0].id, customer_id=customers[0].id,
            title="Send flexible 3-tier pricing proposal to Priya & CFO",
            due_date=d_plus(2), status="Pending", priority="High",
            suggested_message="Hi Priya, attached is the phased quarterly pricing model comparing 6-month TCO against Clari.",
            notes="Critical before Thursday executive review.",
        ),
        FollowUp(
            deal_id=deals[1].id, customer_id=customers[1].id,
            title="Follow up on CFO & InfoSec approval",
            due_date=d_minus(1), status="Pending", priority="High",
            suggested_message="Hi Marcus, checking in on InfoSec review and CFO sign-off ahead of Q2.",
            notes="Overdue by 1 day — escalate gently.",
        ),
        FollowUp(
            deal_id=deals[2].id, customer_id=customers[2].id,
            title="Run 15-rep pilot architecture workshop",
            due_date=d_plus(5), status="Pending", priority="Medium",
            suggested_message="Hi Elena, looking forward to walking your IT team through SSO and pilot onboarding.",
            notes="Confirm sandbox credentials.",
        ),
        FollowUp(
            deal_id=deals[5].id, customer_id=customers[5].id,
            title="Conduct discovery & voice copilot demo",
            due_date=d_plus(3), status="Pending", priority="Medium",
            suggested_message="Hi Rohan, excited to show how persistent deal memory accelerates rep onboarding.",
            notes="Prepare logistics case study.",
        ),
    ]
    db.add_all(followups)

    # Recommendations
    db.add_all([
        Recommendation(
            deal_id=deals[0].id,
            category="Pricing Strategy",
            title="Propose Milestone-Based Flexible Pricing",
            description="Introduce a 60-day pilot tier with quarterly ramp seats to neutralize Clari's lower Year-1 quote.",
            rationale="ABC Technologies requested a flexible pricing model after raising cost concerns vs competitor.",
            priority="High",
            status="Active",
        ),
        Recommendation(
            deal_id=deals[1].id,
            category="Executive Alignment",
            title="Deliver 1-Page CFO ROI & Migration Brief",
            description="Equip Marcus with a CFO business case comparing Salesforce reporting overhead vs Deal Intelligence Agent.",
            rationale="Management approval is currently the primary blocker.",
            priority="High",
            status="Active",
        ),
    ])

    db.flush()
    for d in deals:
        recalculate_deal_risk(db, d)

    db.commit()
