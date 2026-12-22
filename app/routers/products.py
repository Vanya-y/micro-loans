from fastapi import APIRouter, Depends, HTTPException
from ..products import Terms, Product, Update
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db, retry_deadlock
from ..deps import get_current_user, require_roles
from ..ledger import append_event
from ..models import LoanProduct, User

router = APIRouter(prefix="/products", tags=["Loan products"])


@router.get("", response_model=list[Product])
def catalog(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = select(LoanProduct).order_by(LoanProduct.id)
    if user.role not in ("admin", "auditor"):
        query = query.where(LoanProduct.active.is_(True))
    return db.scalars(query).all()


def save(db, product, admin, event):
    try:
        db.flush()
        terms = Product.model_validate(product).model_dump(mode="json")
        append_event(db, event, "product", product.id, {"admin_id": admin.id, "terms": terms})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Product name already in use")
    return product


@router.post("", response_model=Product, status_code=201)
@retry_deadlock
def create(body: Terms, admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    product = LoanProduct(**body.model_dump())
    db.add(product)
    return save(db, product, admin, "PRODUCT_CREATED")


@router.put("/{product_id}", response_model=Product)
@retry_deadlock
def update(product_id: int, body: Update, admin: User = Depends(require_roles("admin")),
           db: Session = Depends(get_db)):
    product = db.get(LoanProduct, product_id, with_for_update=True)
    if not product:
        raise HTTPException(404, "Unknown product")
    if product.version != body.version:
        raise HTTPException(409, "Product changed. Refresh before editing.")
    for key, value in body.model_dump(exclude={"version"}).items():
        setattr(product, key, value)
    product.version += 1
    return save(db, product, admin, "PRODUCT_UPDATED")
