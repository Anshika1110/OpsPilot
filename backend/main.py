from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload
from .database import Base, engine, get_db
from .intelligence import analyze
from .models import Activity, Ticket
from .schemas import DraftUpdate, TicketCreate, TicketOut, TicketPage, Category, Priority, Department
from .auth import require_roles, router as auth_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title="OpsPilot API", version="0.1.0", lifespan=lifespan)
app.include_router(auth_router)

def get_ticket(db: Session, ticket_id: str, lock: bool = False) -> Ticket:
    query = select(Ticket).options(selectinload(Ticket.activities)).where(Ticket.id == ticket_id)
    if lock:
        query = query.with_for_update()
    ticket = db.scalar(query)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket

def record(ticket: Ticket, action: str, detail: str):
    ticket.activities.append(Activity(action=action, detail=detail))

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/tickets", response_model=TicketOut, status_code=201, dependencies=[Depends(require_roles("agent", "admin"))])
async def create_ticket(payload: TicketCreate, db: Session = Depends(get_db)):
    analysis, mode = await analyze(payload)
    ticket = Ticket(id=str(uuid4()), **payload.model_dump(), **analysis.model_dump(), intelligence_mode=mode, status="Open")
    record(ticket, "Created", "Customer request received.")
    record(ticket, "Analyzed and routed", f"{mode} analysis routed this ticket to {analysis.department}.")
    db.add(ticket)
    db.commit()
    return get_ticket(db, ticket.id)


def ticket_conditions(status, q, category, priority, department, view="all"):
    conditions = []
    if status:
        conditions.append(Ticket.status == status)
    if q:
        conditions.append(Ticket.subject.icontains(q, autoescape=True) | Ticket.description.icontains(q, autoescape=True) | Ticket.customer_name.icontains(q, autoescape=True))
    if category:
        conditions.append(Ticket.category == category)
    if priority:
        conditions.append(Ticket.priority == priority)
    if department:
        conditions.append(Ticket.department == department)
    if view == "active":
        conditions.append(Ticket.status != "Resolved")
    elif view == "resolved":
        conditions.append(Ticket.status == "Resolved")
    return conditions


@app.get("/tickets", response_model=list[TicketOut], dependencies=[Depends(require_roles("viewer", "agent", "admin"))])
def list_tickets(status: str | None = None, q: str | None = Query(default=None, max_length=200), category: Category | None = None, priority: Priority | None = None, department: Department | None = None, db: Session = Depends(get_db)):
    conditions = ticket_conditions(status, q, category, priority, department)
    query = select(Ticket).options(selectinload(Ticket.activities)).where(*conditions).order_by(Ticket.created_at.desc(), Ticket.id.desc()).limit(500)
    return list(db.scalars(query).all())


@app.get("/tickets/page", response_model=TicketPage, dependencies=[Depends(require_roles("viewer", "agent", "admin"))])
def ticket_page(page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=100), status: str | None = None, q: str | None = Query(default=None, max_length=200), category: Category | None = None, priority: Priority | None = None, department: Department | None = None, view: Literal["all", "active", "resolved"] = "all", anchor_id: str | None = Query(default=None, max_length=36), sort: Literal["newest", "priority"] = "newest", db: Session = Depends(get_db)):
    conditions = ticket_conditions(status, q, category, priority, department, view)
    priority_rank = case({"Critical": 0, "High": 1, "Medium": 2, "Low": 3}, value=Ticket.priority, else_=4)
    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions)) or 0
    pages = (total + page_size - 1) // page_size
    if anchor_id:
        anchor = db.scalar(select(Ticket).where(Ticket.id == anchor_id, *conditions))
        if not anchor:
            raise HTTPException(404, "Ticket not found in this view")
        newer = or_(Ticket.created_at > anchor.created_at, and_(Ticket.created_at == anchor.created_at, Ticket.id > anchor.id))
        if sort == "priority":
            anchor_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}.get(anchor.priority, 4)
            before_anchor = or_(priority_rank < anchor_rank, and_(priority_rank == anchor_rank, newer))
        else:
            before_anchor = newer
        preceding = db.scalar(select(func.count()).select_from(Ticket).where(*conditions, before_anchor)) or 0
        page = preceding // page_size + 1
    page = min(page, max(pages, 1))
    ordering = (priority_rank, Ticket.created_at.desc(), Ticket.id.desc()) if sort == "priority" else (Ticket.created_at.desc(), Ticket.id.desc())
    query = (select(Ticket).options(selectinload(Ticket.activities)).where(*conditions)
             .order_by(*ordering).offset((page - 1) * page_size).limit(page_size))
    return {"items": list(db.scalars(query).all()), "total": total, "page": page, "page_size": page_size, "pages": pages}

@app.get("/tickets/{ticket_id}", response_model=TicketOut, dependencies=[Depends(require_roles("viewer", "agent", "admin"))])
def ticket_detail(ticket_id: str, db: Session = Depends(get_db)):
    return get_ticket(db, ticket_id)

@app.put("/tickets/{ticket_id}/draft", response_model=TicketOut, dependencies=[Depends(require_roles("agent", "admin"))])
def edit_draft(ticket_id: str, payload: DraftUpdate, db: Session = Depends(get_db)):
    ticket = get_ticket(db, ticket_id, lock=True)
    if ticket.status == "Resolved":
        raise HTTPException(409, "Resolved tickets cannot be edited")
    ticket.response_draft = payload.response_draft
    ticket.status = "In Review"
    record(ticket, "Draft edited", "Response draft saved for review.")
    db.commit()
    return get_ticket(db, ticket_id)

@app.post("/tickets/{ticket_id}/approve", response_model=TicketOut, dependencies=[Depends(require_roles("agent", "admin"))])
def approve(ticket_id: str, payload: DraftUpdate | None = None, db: Session = Depends(get_db)):
    ticket = get_ticket(db, ticket_id, lock=True)
    if ticket.status in ("Resolved", "Approved"):
        raise HTTPException(409, "Ticket is already approved or resolved")
    if payload is not None and ticket.response_draft != payload.response_draft:
        ticket.response_draft = payload.response_draft
        record(ticket, "Draft edited", "Response draft saved as part of agent approval.")
    ticket.status = "Approved"
    record(ticket, "Response approved", "Agent approved the draft. No message was sent.")
    db.commit()
    return get_ticket(db, ticket_id)

@app.post("/tickets/{ticket_id}/regenerate", response_model=TicketOut, dependencies=[Depends(require_roles("agent", "admin"))])
async def regenerate(ticket_id: str, db: Session = Depends(get_db)):
    ticket = get_ticket(db, ticket_id, lock=True)
    if ticket.status == "Resolved":
        raise HTTPException(409, "Resolved tickets cannot be edited")
    payload = TicketCreate(customer_name=ticket.customer_name, customer_email=ticket.customer_email, subject=ticket.subject, description=ticket.description)
    result, mode = await analyze(payload)
    ticket.response_draft = result.response_draft
    ticket.status = "In Review"
    record(ticket, "Draft regenerated", f"{mode} generated a new draft; classification was retained.")
    db.commit()
    return get_ticket(db, ticket_id)

@app.post("/tickets/{ticket_id}/reject", response_model=TicketOut, dependencies=[Depends(require_roles("agent", "admin"))])
def reject(ticket_id: str, db: Session = Depends(get_db)):
    ticket = get_ticket(db, ticket_id, lock=True)
    if ticket.status == "Resolved":
        raise HTTPException(409, "Resolved tickets cannot be edited")
    ticket.status = "In Review"
    record(ticket, "Response rejected", "Agent requested further review.")
    db.commit()
    return get_ticket(db, ticket_id)

@app.post("/tickets/{ticket_id}/resolve", response_model=TicketOut, dependencies=[Depends(require_roles("agent", "admin"))])
def resolve(ticket_id: str, db: Session = Depends(get_db)):
    ticket = get_ticket(db, ticket_id, lock=True)
    if ticket.status != "Approved":
        raise HTTPException(409, "Approve the response before resolving")
    ticket.status = "Resolved"
    record(ticket, "Resolved", "Agent marked the ticket resolved; no external action was performed.")
    db.commit()
    return get_ticket(db, ticket_id)

@app.get("/analytics/summary", dependencies=[Depends(require_roles("viewer", "agent", "admin"))])
def analytics(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Ticket)) or 0
    resolved = db.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "Resolved")) or 0
    def counts(column):
        return [{"name": name, "count": count} for name, count in db.execute(select(column, func.count()).group_by(column)).all()]
    resolution_counts = {}
    for created_at in db.scalars(select(Activity.created_at).where(Activity.action == "Resolved")):
        day = created_at.date().isoformat()
        resolution_counts[day] = resolution_counts.get(day, 0) + 1
    trend = [{"date": day, "resolved": resolution_counts[day]} for day in sorted(resolution_counts)]
    return {"total": total, "open": total - resolved, "resolved": resolved, "resolution_rate": round(resolved / total * 100, 1) if total else 0, "categories": counts(Ticket.category), "sentiments": counts(Ticket.sentiment), "departments": counts(Ticket.department), "priorities": counts(Ticket.priority), "resolution_trend": trend}
