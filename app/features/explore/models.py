from app import db


class DatasetSearchState(db.Model):
    __tablename__ = "dataset_search_state"

    id = db.Column(db.Integer, primary_key=True)
    generation = db.Column(db.BigInteger, nullable=False, default=0)
    pending = db.Column(db.BigInteger, nullable=False, default=0)
    rebuilt_through = db.Column(db.BigInteger)
