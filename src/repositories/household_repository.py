from typing import List, Optional
from sqlalchemy.orm import Session
from src.db.models import Household, HouseholdMember, User

def create_household(db: Session, owner: User, name: str, tz: str = "UTC") -> Household:
    """Create a new household and set the creator as owner."""
    household = Household(name=name, tz=tz)
    db.add(household)
    db.flush()

    membership = HouseholdMember(
        household_id=household.id,
        user_id=owner.id,
        role="owner"
    )
    db.add(membership)
    db.commit()
    db.refresh(household)
    return household

def is_household_member(db: Session, household_id: str, user_id: str) -> bool:
    """Check if user belongs to the specified household."""
    member = db.query(HouseholdMember).filter(
        HouseholdMember.household_id == household_id,
        HouseholdMember.user_id == user_id
    ).first()
    return member is not None

def get_user_households(db: Session, user_id: str) -> List[Household]:
    """Retrieve all households that the user belongs to."""
    return db.query(Household).join(HouseholdMember).filter(
        HouseholdMember.user_id == user_id
    ).all()
