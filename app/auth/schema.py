"""Additive authentication state. No plaintext TOTP secrets are stored."""
from sqlalchemy import Table, Column, String, Integer, BigInteger, Text, JSON
from app.db.schema import metadata, fk, idcol

mfa = Table('user_mfa', metadata, fk('user_id', 'users', primary_key=True),
    Column('nonce', String(32), nullable=False), Column('ciphertext', Text, nullable=False),
    Column('key_version', Integer, nullable=False), Column('confirmed_at', BigInteger),
    Column('last_counter', BigInteger, nullable=False), Column('revision', Integer, nullable=False))
recovery = Table('mfa_recovery', metadata, Column('code_hash', String(64), primary_key=True),
    fk('user_id', 'users', nullable=False), Column('used_at', BigInteger))
profiles = Table('user_profiles', metadata, fk('user_id', 'users', primary_key=True),
    Column('surname', String(80), nullable=False), Column('first_name', String(80), nullable=False),
    Column('patronymic', String(80), nullable=False))
confirmations = Table('action_confirmations', metadata, Column('token_hash', String(64), primary_key=True),
    fk('user_id', 'users', nullable=False), Column('session_hash', String(64), nullable=False),
    Column('action', String(80), nullable=False), Column('project_id', String(36), nullable=False),
    Column('payload_hash', String(64), nullable=False), Column('expires_at', BigInteger, nullable=False),
    Column('used_at', BigInteger))
TABLES = (mfa, recovery, profiles, confirmations)
