"""SQLAlchemy database models."""
import datetime
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey, JSON, Boolean
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


class Person(Base):
    __tablename__ = "persons"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    linkedin_url = Column(String(500), nullable=False)
    instagram_url = Column(String(500), nullable=False)
    photo_url = Column(String(500), default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    profile = relationship("Profile", back_populates="person", uselist=False, cascade="all, delete-orphan")
    dates_as_person1 = relationship("Date", foreign_keys="Date.person1_id", back_populates="person1", cascade="all, delete-orphan")
    dates_as_person2 = relationship("Date", foreign_keys="Date.person2_id", back_populates="person2", cascade="all, delete-orphan")
    rankings = relationship("Ranking", foreign_keys="Ranking.person_id", back_populates="person", cascade="all, delete-orphan")


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    person_id = Column(Integer, ForeignKey("persons.id"), unique=True, nullable=False)
    bio = Column(Text, default="")
    headline = Column(String(500), default="")
    location = Column(String(255), default="")
    needs = Column(JSON, default=list)
    hobbies = Column(JSON, default=list)
    interests = Column(JSON, default=list)
    qualities = Column(JSON, default=list)
    personality_summary = Column(Text, default="")
    conversation_style = Column(Text, default="")
    ideal_partner = Column(Text, default="")
    raw_linkedin = Column(Text, default="")
    raw_instagram = Column(Text, default="")
    analyzed = Column(Boolean, default=False)
    analyzed_at = Column(DateTime, nullable=True)

    person = relationship("Person", back_populates="profile")


class Date(Base):
    __tablename__ = "dates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    person1_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    person2_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    transcript = Column(JSON, default=list)  # list of {speaker, message}
    person1_score = Column(Float, default=0.0)
    person2_score = Column(Float, default=0.0)
    person1_chemistry = Column(Text, default="")
    person2_chemistry = Column(Text, default="")
    status = Column(String(50), default="pending")  # pending, in_progress, completed
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    person1 = relationship("Person", foreign_keys=[person1_id], back_populates="dates_as_person1")
    person2 = relationship("Person", foreign_keys=[person2_id], back_populates="dates_as_person2")


class Ranking(Base):
    __tablename__ = "rankings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    ranked_person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    compatibility_score = Column(Float, default=0.0)
    rank = Column(Integer, default=0)
    reasoning = Column(Text, default="")
    chemistry_score = Column(Float, default=0.0)
    interest_overlap = Column(Float, default=0.0)
    values_alignment = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    person = relationship("Person", foreign_keys=[person_id], back_populates="rankings")
    ranked_person = relationship("Person", foreign_keys=[ranked_person_id])
