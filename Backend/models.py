from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from database import Base
from datetime import datetime

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, unique=True, index=True)
    display_name = Column(String, nullable=True)
    password_hash = Column(String, nullable=True)
    strong_topics = Column(String)  # Stored as comma-separated values
    weak_topics = Column(String)    # Stored as comma-separated values
    current_availability = Column(Boolean, default=True)
    cognitive_state = Column(String, default="neutral")
    experience_points = Column(Integer, default=0)
    level = Column(Integer, default=1)
    rank_title = Column(String, default="Initiate")


class DuoQuestSession(Base):
    __tablename__ = "duo_quest_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, unique=True, index=True)

    user_a_id = Column(String, index=True)
    user_b_id = Column(String, index=True)

    shared_mission = Column(String)
    teaching_topic = Column(String)
    learning_topic = Column(String)

    status = Column(String, default="active")  # active | completed | cancelled

    score_a = Column(Integer, default=0)
    score_b = Column(Integer, default=0)

    last_feedback = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
