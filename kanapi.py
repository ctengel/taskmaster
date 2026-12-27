"""KanBan API and DataBase"""

import datetime
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException
from sqlmodel import Field, SQLModel, Session, create_engine, Relationship, select

SQLITE_FILE = 'kanban.test.db'
SQLITE_URL = f"sqlite:///{SQLITE_FILE}"
MIN_ORDER = 1
MAX_ORDER = 2147483646

class Category(SQLModel, table=True):
    """A type of card with a given color, similar to a context"""
    category_id: int = Field(primary_key = True)
    category_name: str
    category_color: Optional[str] = None

class Board(SQLModel, table=True):
    """A KanBan board with lists on it"""
    board_id: int = Field(primary_key = True)
    user: Optional[str] = None
    category_id: Optional[int] = Field(default=None, foreign_key="category.category_id")

class ListBase(SQLModel):
    """A list of cards that may be on a Board"""
    list_name: str
    board_order: Optional[int] = None
    category_id: Optional[int] = Field(default=None, foreign_key="category.category_id")
    list_limit: Optional[int] = None
    list_wakeup: Optional[datetime.date] = None
    board_id: Optional[int] = Field(default=None, foreign_key="board.board_id")
    list_closed: bool = False
    board_summary: bool = False
    list_poms_disp: bool = False


class List(ListBase, table=True):
    """A table of lists"""
    list_id: int | None = Field(primary_key=True, default=None)
    cards: list["Card"] = Relationship(back_populates="list_")


class CardBase(SQLModel):
    """Base card from which all other cards are modeled"""
    card_name: str
    card_due: Optional[datetime.date] = None
    category_id: int = Field(foreign_key="category.category_id")
    list_order: Optional[int] = None
    card_open: Optional[datetime.date] = None
    card_closed: Optional[datetime.date] = None
    card_duplicate: bool = False
    card_pom_tgt: Optional[int] = None


class CardPatch(SQLModel):
    """Card Patch"""
    card_name: str | None = None
    card_due: Optional[datetime.date] = None
    card_pom_tgt: Optional[int] = None


class Card(CardBase, table=True):
    """An index card or task"""
    card_id: int = Field(primary_key = True)
    list_id: int = Field(foreign_key="list.list_id")
    list_: List = Relationship(back_populates="cards")

class CardWithoutList(CardBase):
    """A card explicitly without a list... to prevent infinite recursion"""
    card_id: int
    list_id: int

class CardMove(SQLModel):
    """A request to move a single card"""
    list_id: Optional[int] = None
    list_order: Optional[int] = None
    after_card: Optional[int] = None
    before_card: Optional[int] = None

class ListMove(SQLModel):
    """A request to split/merge/move a list"""
    # TODO add selectors to split part of list
    # TODO something to control whether we go to front or back of dest list
    list_id: Optional[int] = None  # NOTE this is the destination list
    category_id: Optional[int] = None  # NOTE this will filter the items
    delete: Optional[bool] = False

class ListMoveResult(SQLModel):
    """Result of moving a list"""
    success: Optional[bool] = True

class CardClose(SQLModel):
    """A request to close a card"""
    list_id: Optional[int] = None

class ListWithCards(ListBase):
    """A list that includes details of cards on it"""
    list_id: int
    cards: list[CardWithoutList] = []

connect_args = {"check_same_thread": False}
engine = create_engine(SQLITE_URL, echo=True, connect_args=connect_args)

def create_db_and_tables():
    """Create DB schema"""
    SQLModel.metadata.create_all(engine)

app = FastAPI(
        title="TaskMaster KanBan API"
        )

def get_session():
    """Get a DB session"""
    with Session(engine) as session:
        yield session


@app.on_event("startup")
def on_startup():
    """Startup of app function that ensures schema creation"""
    create_db_and_tables()

def generate_list_order(existing: list[Card], before: int = None, after: int = None) -> int:
    """Return a position, re-spacing numbered cards in place if necessary."""
    assert not (before and after)
    # Match get_list's stable sort so tied cards remain individually addressable.
    ordered = sorted((c for c in existing if c.list_order is not None), key=card_list_order)
    position = len(ordered)
    if ordered and (before or after):
        targets = [c for c in existing if c.card_id == (before or after)]
        assert len(targets) == 1
        target = targets[0]
        if target.list_order is not None:
            position = ordered.index(target) + (0 if before else 1)
        elif before:
            position = 0

    lower = ordered[position - 1].list_order if position else MIN_ORDER
    upper = ordered[position].list_order if position < len(ordered) else MAX_ORDER
    if upper - lower > 1 and len({c.list_order for c in ordered}) == len(ordered):
        return (lower + upper) // 2

    # The gap is exhausted or there are already ties. Reserve one slot for the
    # insertion and let the caller commit all position changes together.
    step = (MAX_ORDER - MIN_ORDER) // (len(ordered) + 2)
    for index, card in enumerate(ordered, start=1):
        slot = index if index <= position else index + 1
        card.list_order = MIN_ORDER + slot * step
    return MIN_ORDER + (position + 1) * step

def card_list_order(card: Card) -> int:
    """Given a card, return the order; safe for sorting"""
    if not card.list_order:
        return 0
    return card.list_order


@app.get("/lists/{list_id}", response_model=ListWithCards)
def get_list(*, session: Session = Depends(get_session), list_id: int):
    """Get a list of cards by ID"""
    list_ = session.get(List, list_id)
    if not list_:
        raise HTTPException(status_code=404)
    # TODO is there a way to ask SQL to do this for us
    list_.cards.sort(key=card_list_order)
    return list_

@app.post("/lists/{list_id}/cards/", response_model=Card)
def post_card(*, session: Session = Depends(get_session), list_id: int, card: CardBase):
    """Add a card to a list"""
    list_ = session.get(List, list_id)
    if not list_:
        raise HTTPException(status_code=404)
    new_card = Card(list_id=list_id, **card.dict())
    if not new_card.list_order:
        new_card.list_order = generate_list_order(list_.cards)
    new_card.card_open = datetime.date.today()
    session.add(new_card)
    session.commit()
    session.refresh(new_card)
    return new_card

@app.post("/lists/", response_model=List)
def post_list(*, session: Session = Depends(get_session), list_: ListBase):
    """Create a list"""
    db_list = List.model_validate(list_)
    session.add(db_list)
    session.commit()
    session.refresh(db_list)
    return db_list

@app.post("/categories/", response_model=Category)
def post_category(*, session: Session = Depends(get_session), category_: Category):
    """Create a category"""
    session.add(category_)
    session.commit()
    session.refresh(category_)
    return category_

@app.post("/cards/{card_id}/move", response_model=Card)
def move_card(*, session: Session = Depends(get_session), card_id: int, card_move: CardMove):
    """Move a card, either within a list or to a different list"""
    card = session.get(Card, card_id)
    if card_move.list_id:
        # TODO validate category etc
        card.list_id = card_move.list_id
    if card_move.list_order:
        # TODO do this as validation
        assert not card_move.before_card
        assert not card_move.after_card
        card.list_order = card_move.list_order
    else:
        assert not (card_move.before_card and card_move.after_card)
        if card_move.list_id:
            card.list_order = None
            # NOTE this may be inefficient
            session.commit()
            session.refresh(card)
        all_cards = list(card.list_.cards)
        if card_move.before_card:
            card.list_order = generate_list_order(all_cards, before=card_move.before_card)
        elif card_move.after_card:
            card.list_order = generate_list_order(all_cards, after=card_move.after_card)
        else:
            card.list_order = generate_list_order(all_cards)
    session.commit()
    session.refresh(card)
    return card

@app.post("/cards/{card_id}/close", response_model=Card)
def close_card(*, session: Session = Depends(get_session), card_id: int, card_close: CardClose):
    """Complete a task"""
    # TODO duplicate
    card = session.get(Card, card_id)
    list_ = None
    if card_close.list_id:
        list_ = session.get(List, card_close.list_id)
        assert list_.list_closed
        card.list_id = list_.list_id
    else:
        if not card.list_.list_closed:
            # TODO category?
            statement = select(List).where(List.list_closed)
            list_ = session.exec(statement).one()
            card.list_id = list_.list_id
    card.card_closed = datetime.date.today()
    card.list_order = None
    session.commit()
    session.refresh(card)
    return card

@app.patch("/cards/{card_id}", response_model=Card)
def patch_card(*, session: Session = Depends(get_session), card_id: int, card_patch: CardPatch):
    """Update certian fields in a card"""
    card = session.get(Card, card_id)
    if not card:
        raise HTTPException(status_code=404)
    card_data = card_patch.model_dump(exclude_unset=True)
    card.sqlmodel_update(card_data)
    #session.add(card)
    session.commit()
    session.refresh(card)
    return card

@app.get("/cards/{card_id}", response_model=Card)
def one_card(*, session: Session = Depends(get_session), card_id: int):
    """Update certian fields in a card"""
    card = session.get(Card, card_id)
    if not card:
        raise HTTPException(status_code=404)
    return card

@app.get("/lists/", response_model=list[List])
def get_lists(*, session: Session = Depends(get_session)):
    """Get all lists"""
    lists = session.exec(select(List)).all()
    return lists

@app.get("/categories/", response_model=list[Category])
def get_categories(*, session: Session = Depends(get_session)):
    """Get all categories"""
    categories = session.exec(select(Category)).all()
    return categories

@app.post("/lists/{list_id}/move", response_model=ListMoveResult)
def move_list(*, session: Session = Depends(get_session), list_id: int, directions: ListMove):
    """Perform a bulk operation on a list, often merging all/part with another"""
    # TODO implement all CardMove features
    assert directions.list_id
    assert not directions.delete
    assert not directions.category_id
    start_list = session.get(List, list_id)
    if not start_list:
        raise HTTPException(status_code=404)
    end_list = session.get(List, directions.list_id)
    if not end_list:
        raise HTTPException(status_code=400)  # TODO correct
    for card in start_list.cards:
        card.list_id = end_list.list_id
    session.commit()
    return ListMoveResult()  # TODO boring...
