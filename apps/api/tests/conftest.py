# docextract-ai/apps/api/tests/conftest.py

"""Shared pytest fixtures."""

import decimal
import time
from collections.abc import Callable, Iterator

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.models import Document, Organization, Role, User, UserRole
from app.db.session import get_db
from app.main import app
from app.storage.factory import get_storage
from tests.fakes import FakeStorageProvider


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Yield a TestClient (httpx-backed) with the app lifespan running."""
    with TestClient(app) as test_client:
        yield test_client


# ----------------------------------------------------------------------
# Database fixtures (Phase 3)
# ----------------------------------------------------------------------


@pytest.fixture(scope="session")
def db_engine():
    """The engine the APP itself uses in the test environment.

    Built from the same ``DATABASE_URL`` setting the application reads, so
    tests exercise exactly the engine/pool/session stack production code
    will use — not a parallel one that drifts from it. Session-scoped
    because engine creation is expensive and one engine serves the whole
    run; tests roll back or truncate rather than rebuilding it.
    """
    engine = create_engine(
        get_settings().DATABASE_URL,
        pool_pre_ping=True,
        echo=get_settings().DB_ECHO,
    )
    yield engine
    engine.dispose()


# Tables the pre-session sweep empties, child (FK-referencing) first so the
# DELETEs never violate a foreign key. The demo roster and its org are the
# one thing deliberately kept (their rows are the world the demo-user
# fixtures expect to find), which is why the users/organizations deletes
# carry WHERE guards instead of clearing the tables.
CLEANUP_TABLE_ORDER = (
    "audit_logs",
    "review_actions",
    "extracted_fields",
    "extracted_tables",
    "extraction_jobs",
    "exports",
    "document_pages",
    "documents",
    "user_roles",
)


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_database(db_engine):
    """Clean up test database before and after the test session.

    A belt-and-braces sweep around the whole run, on top of the per-test
    rollback ``db_session`` already guarantees. It exists because the suite
    shares one database file across runs, and history has shown two ways
    rows can outlive their test: runs from before the savepoint recipe
    (real commits), and a crash mid-run that tears down connections
    without the rollback. Either leaves a deactivated demo viewer or a
    stale document that fails every later run's first tests — the storage
    sum expecting 3072 bytes but finding 4096 was exactly a leftover
    store-1.pdf row from a previous session.

    Ordering is why this works: session-scoped autouse fixtures
    instantiate before any function-scoped fixture (pytest runs
    higher-scoped fixtures first, and autouse first within a scope), and
    it depends on ``db_engine`` so the engine exists when it runs. The
    sweep therefore completes before the first ``db_session`` opens its
    external transaction, and the after-session sweep runs once the last
    one has rolled back.
    """
    with db_engine.connect() as conn:
        for table in CLEANUP_TABLE_ORDER:
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("DELETE FROM users WHERE email NOT LIKE '%@demo.docextract.ai'"))
        conn.execute(text("DELETE FROM organizations WHERE slug != 'demo-org'"))
        conn.commit()

    yield

    # After the session (optional, for debugging): leave the database as
    # blank as it started, so even an inspection between runs sees no
    # residue from this one.
    with db_engine.connect() as conn:
        for table in CLEANUP_TABLE_ORDER:
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("DELETE FROM users WHERE email NOT LIKE '%@demo.docextract.ai'"))
        conn.execute(text("DELETE FROM organizations WHERE slug != 'demo-org'"))
        conn.commit()


@pytest.fixture()
def db_session(db_engine) -> Iterator[Session]:
    """A session joined to one rolled-back external transaction per test.

    This is the SQLAlchemy-documented "joining a session into an external
    transaction" test recipe: a real database transaction is opened on a
    dedicated connection, and the session is bound to that connection with
    ``join_transaction_mode="create_savepoint"``. The session then
    implements its BEGIN/COMMIT/ROLLBACK as SAVEPOINTs layered inside the
    external transaction — so when application code under test calls
    ``db.commit()`` (the admin retry route commits at the route by design),
    the commit only releases a savepoint. The external transaction is
    never committed; the single ``transaction.rollback()`` at teardown
    undoes everything the test did, commits included.

    Without this, any route that commits (retry, user management, upload
    confirm) persists its rows for real into the shared test database —
    the exact cross-run pollution that left a deactivated demo viewer in
    the file (every later viewer test then failed 401 instead of 403,
    because get_current_user refuses inactive users) and inflated the
    storage sums.
    """
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def committed_db_session(db_engine) -> Iterator[Session]:
    """A session whose commit reaches the database for real.

    The queue is cross-connection state: ``claim_and_process_job`` opens
    its own ``SessionLocal`` on a second connection, and the SKIP LOCKED
    tests claim through two more. A row is invisible to all of them until
    a real commit lands — which is exactly what the savepoint-recipe
    ``db_session`` must never do (its commits only release savepoints so
    the external transaction stays rollbackable). Seeding those tests
    through ``db_session`` would leave the worker staring at an empty
    queue: the claim's SELECT runs on another connection and cannot see
    uncommitted rows, so ``claim_job`` returns None. This fixture is the
    deliberate escape hatch for the tests whose subject IS that
    cross-connection visibility; everything else keeps the rollback
    recipe.

    The price of a real commit is real rows, so teardown deletes
    everything this session could have created — the same child-first
    sweep ``cleanup_test_database`` runs around the session, with the
    same WHERE guards that keep the demo roster. No committed residue
    survives the test, matching the isolation the rolled-back tests get.
    """
    factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        with db_engine.begin() as conn:
            for table in CLEANUP_TABLE_ORDER:
                conn.execute(text(f"DELETE FROM {table}"))
            conn.execute(text("DELETE FROM users WHERE email NOT LIKE '%@demo.docextract.ai'"))
            conn.execute(text("DELETE FROM organizations WHERE slug != 'demo-org'"))


@pytest.fixture()
def client_with_db(db_engine, db_session) -> Iterator[TestClient]:
    """TestClient whose ``get_db`` dependency yields from the test session.

    The override is what wires the app to the SAME engine the fixtures use:
    without it the app would build its own engine from the environment and
    the readiness probe would test a different database than the fixtures
    migrated. It is a real generator dependency with the same shape as
    ``app.db.session.get_db`` (yield, then close handling stays with the
    fixture's rollback), so FastAPI treats it exactly like the original.
    """

    def _override_get_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


# ----------------------------------------------------------------------
# Auth fixtures (Phase 4)
# ----------------------------------------------------------------------


@pytest.fixture
def supabase_jwt_secret() -> str:
    """Return the JWT signing secret tests use to mint tokens."""
    return get_settings().SUPABASE_JWT_SECRET


@pytest.fixture
def create_test_token() -> Callable[..., str]:
    """Return a helper that mints a Supabase-shaped test JWT.

    The defaults reproduce exactly what the validator checks — HS256 with
    ``SUPABASE_JWT_SECRET`` and ``iss`` = ``settings.jwt_issuer`` — so a
    default-minted token is indistinguishable from a real Supabase token to
    the validation path. Tests override ``secret`` to forge a bad signature
    or ``exp_offset_seconds`` to mint an expired token; every other attack
    (unknown email, inactive user, missing roles) needs a perfectly valid
    token, which is the point.
    """

    def _create_test_token(
        email: str,
        exp_offset_seconds: int = 300,
        secret: str | None = None,
        issuer: str | None = None,
    ) -> str:
        """Generate a test JWT signed with SUPABASE_JWT_SECRET."""
        settings = get_settings()
        now = int(time.time())
        claims: dict[str, object] = {
            "email": email,
            "iat": now,
            "exp": now + exp_offset_seconds,
            "iss": issuer if issuer is not None else settings.jwt_issuer,
        }
        return jwt.encode(claims, key=secret or settings.SUPABASE_JWT_SECRET, algorithm="HS256")

    return _create_test_token


@pytest.fixture
def seed_test_user(db_session: Session) -> Callable[..., User]:
    """Return a helper that creates a user (with roles) for testing.

    Rows are flushed into the test transaction, never committed: the
    ``db_session`` rollback at teardown wipes them, so each test seeds its
    own users without polluting the shared database or other tests. The
    org and any requested roles are get-or-created on their natural keys so
    a test can ask for ``roles=["admin"]`` whether or not the Phase 3 seed
    has run against the same database.
    """

    def _seed_test_user(
        email: str,
        roles: list[str] | None = None,
        is_active: bool = True,
        org_slug: str = "auth-test-org",
    ) -> User:
        """Create a user with specified roles for testing."""
        org = db_session.execute(
            select(Organization).where(Organization.slug == org_slug)
        ).scalar_one_or_none()
        if org is None:
            org = Organization(name="Auth Test Org", slug=org_slug, settings_json={})
            db_session.add(org)
            db_session.flush()

        user = User(
            organization_id=org.id,
            email=email,
            full_name=f"Test {email.split('@')[0].capitalize()}",
            is_active=is_active,
        )
        db_session.add(user)
        db_session.flush()

        for role_name in roles or []:
            role = db_session.execute(
                select(Role).where(Role.name == role_name)
            ).scalar_one_or_none()
            if role is None:
                role = Role(name=role_name, description="Created by auth tests")
                db_session.add(role)
                db_session.flush()
            db_session.add(UserRole(user_id=user.id, role_id=role.id))
        db_session.flush()
        return user

    return _seed_test_user


# ----------------------------------------------------------------------
# Storage fixtures (Phase 5)
# ----------------------------------------------------------------------


@pytest.fixture
def storage_override() -> Iterator[FakeStorageProvider]:
    """Install FakeStorageProvider as the app's storage dependency.

    The override is the whole difference between the CI suite and a
    live run: the real flow (endpoints, services, database) executes
    against an in-memory bucket instead of Supabase or MinIO, so no
    credentials, network, or bucket exist anywhere in the test run.
    Popping the override in teardown keeps the app's real wiring for
    any test that wants it (the live round-trip script does).
    """
    fake = FakeStorageProvider()
    app.dependency_overrides[get_storage] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_storage, None)


# ----------------------------------------------------------------------
# Review fixtures (Phase 8)
# ----------------------------------------------------------------------


@pytest.fixture
def seed_document_with_fields(db_session: Session) -> Callable[..., Document]:
    """Return a helper that seeds a document plus five extracted fields.

    The three fields model the review states a real document arrives with:
    one low-confidence required field the reviewer must resolve, one
    high-confidence required field ready to accept, and one optional
    low-confidence field that routes to review but never blocks approval.
    A job row is seeded too because ``extracted_fields.job_id`` is
    NOT NULL — the fields belong to the run that produced them.

    Rows live inside the test transaction: rollback at teardown wipes them
    exactly like every other seeded row in this suite.

    Args:
        db_session: The per-test rollback session all seeded rows go into.

    Returns:
        A helper creating (org, user, job, document, 5 fields) per call;
        each call gets fresh rows so tests never share state.
    """

    def _seed_document_with_fields(
        email: str = "reviewer@t.dev",
        org_slug: str = "review-test-org",
        roles: list[str] | None = None,
    ) -> Document:
        """Create org/user/job/document plus 5 fields; return the document.

        The user is seeded with roles directly (default: reviewer) so tests
        never need a second user that could collide on email across orgs
        (the JWT lookup is by email alone, so two orgs holding the same
        email makes the document invisible to the second one).
        """
        import uuid

        from app.db.models import ExtractedField, ExtractionJob
        from app.domain.enums import DocumentStatus, FieldReviewStatus, JobStatus

        org = db_session.execute(
            select(Organization).where(Organization.slug == org_slug)
        ).scalar_one_or_none()
        if org is None:
            org = Organization(name="Review Test Org", slug=org_slug, settings_json={})
            db_session.add(org)
            db_session.flush()

        user = db_session.execute(
            select(User).where(User.organization_id == org.id, User.email == email)
        ).scalar_one_or_none()
        if user is None:
            user = User(
                organization_id=org.id,
                email=email,
                full_name="Review Seeder",
                is_active=True,
            )
            db_session.add(user)
            db_session.flush()

        for role_name in roles or ["reviewer"]:
            role = db_session.execute(
                select(Role).where(Role.name == role_name)
            ).scalar_one_or_none()
            if role is None:
                role = Role(name=role_name, description="Created by review tests")
                db_session.add(role)
                db_session.flush()
            membership = db_session.execute(
                select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == role.id)
            ).scalar_one_or_none()
            if membership is None:
                db_session.add(UserRole(user_id=user.id, role_id=role.id))
                db_session.flush()

        document = Document(
            organization_id=org.id,
            uploaded_by=user.id,
            file_name="invoice.pdf",
            content_type="application/pdf",
            sha256=uuid.uuid4().hex,
            size_bytes=2048,
            page_count=1,
            storage_path=f"{org.id}/{uuid.uuid4()}.pdf",
            status=DocumentStatus.NEEDS_REVIEW,
            parsing_mode="text",
        )
        db_session.add(document)
        db_session.flush()

        job = ExtractionJob(
            organization_id=org.id,
            document_id=document.id,
            idempotency_key=f"seed-{uuid.uuid4().hex[:12]}",
            status=JobStatus.SUCCEEDED,
            mode="mock",
            pipeline_version="1.0.0",
            schema_version="1.0.0",
        )
        db_session.add(job)
        db_session.flush()

        fields = [
            ExtractedField(
                organization_id=org.id,
                document_id=document.id,
                job_id=job.id,
                field_key="invoice_total",
                field_label="Invoice Total",
                value_text="1250.00",
                confidence=decimal.Decimal("0.4200"),
                source="mock",
                page_number=1,
                review_status=FieldReviewStatus.PENDING,
                is_required=True,
            ),
            ExtractedField(
                organization_id=org.id,
                document_id=document.id,
                job_id=job.id,
                field_key="invoice_number",
                field_label="Invoice Number",
                value_text="INV-2026-001",
                confidence=decimal.Decimal("0.9800"),
                source="mock",
                page_number=1,
                review_status=FieldReviewStatus.PENDING,
                is_required=True,
            ),
            ExtractedField(
                organization_id=org.id,
                document_id=document.id,
                job_id=job.id,
                field_key="vendor_note",
                field_label="Vendor Note",
                value_text="Payable within 30 days",
                confidence=decimal.Decimal("0.4100"),
                source="mock",
                page_number=1,
                review_status=FieldReviewStatus.PENDING,
                is_required=False,
            ),
            # The document-type schema's four required roles must each be
            # carried by SOME key, or approval's required_field_missing
            # blocker would fire on every fixture-based document: these
            # two satisfy the date and vendor roles. Row-level
            # is_required stays False (high confidence, pending) so the
            # unresolved/low-confidence blockers behave exactly as the
            # original three fields shaped them.
            ExtractedField(
                organization_id=org.id,
                document_id=document.id,
                job_id=job.id,
                field_key="vendor_name",
                field_label="Vendor Name",
                value_text="Nordwind GmbH",
                confidence=decimal.Decimal("0.9500"),
                source="mock",
                page_number=1,
                review_status=FieldReviewStatus.PENDING,
                is_required=False,
            ),
            ExtractedField(
                organization_id=org.id,
                document_id=document.id,
                job_id=job.id,
                field_key="due_date",
                field_label="Due Date",
                value_text="2026-01-15",
                confidence=decimal.Decimal("0.9500"),
                source="mock",
                page_number=1,
                review_status=FieldReviewStatus.PENDING,
                is_required=False,
            ),
        ]
        db_session.add_all(fields)
        db_session.flush()
        return document

    return _seed_document_with_fields


# ----------------------------------------------------------------------
# Asymmetric (ES256) fixtures (Phase 9C.1)
# ----------------------------------------------------------------------


@pytest.fixture(scope="session")
def es256_test_keypair():
    """Session-scoped ECC keypair for minting ES256 test tokens.

    Generated once per test session — expensive, and the public key is
    what the fake JWKS client serves, so it must be stable across tests.
    """
    from cryptography.hazmat.primitives.asymmetric import ec

    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()
    return private_key, public_key


@pytest.fixture
def create_es256_test_token(es256_test_keypair):
    """Mint a locally-signed ES256 token with the same claims Supabase sends."""
    from datetime import UTC, datetime, timedelta

    import jwt

    private_key, _ = es256_test_keypair

    def _factory(
        email: str,
        kid: str = "test-es256-key",
        exp_offset_seconds: int = 3600,
    ) -> str:
        now = datetime.now(UTC)
        payload = {
            "sub": email,
            "email": email,
            "iss": get_settings().jwt_issuer,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=exp_offset_seconds)).timestamp()),
            "role": "authenticated",
        }
        return jwt.encode(
            payload,
            private_key,
            algorithm="ES256",
            headers={"kid": kid},
        )

    return _factory


@pytest.fixture
def fake_jwks_client(monkeypatch, es256_test_keypair):
    """Patch the module-level JWKS client in jwt_validator to serve the test
    public key, so ES256 tests never hit the network.
    """
    from app.auth import jwt_validator

    _, public_key = es256_test_keypair
    kid = "test-es256-key"

    class FakeSigningKey:
        def __init__(self, key):
            self.key = key

    class FakeJWKClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_signing_key(self, target_kid):
            if target_kid != kid:
                from jwt import PyJWKClientError

                raise PyJWKClientError(f"unknown kid: {target_kid}")
            return FakeSigningKey(public_key)

        def get_signing_key_from_jwt(self, token):
            header = jwt.get_unverified_header(token)
            return self.get_signing_key(header.get("kid"))

    monkeypatch.setattr(jwt_validator, "_get_jwk_client", lambda settings: FakeJWKClient())


# ----------------------------------------------------------------------
# Phase 11.5 fixtures (admin operations, capability gates, scoped queries)
# ----------------------------------------------------------------------


@pytest.fixture
def organization(db_session: Session) -> Organization:
    """Return the demo organization, creating it if absent."""
    org = db_session.execute(
        select(Organization).where(Organization.slug == "demo-org")
    ).scalar_one_or_none()
    if org is None:
        org = Organization(name="Demo Organization", slug="demo-org", settings_json={})
        db_session.add(org)
        db_session.flush()
    return org


def _demo_user(db_session: Session, email: str) -> User:
    """Return one demo user, self-healing whatever a polluted prior run left.

    ``app.db.seed.seed`` is get-or-create, so on a database a previous
    (pre-savepoint) run polluted it happily returns stale rows: a viewer
    deactivated by a committed ``DELETE /users/{id}`` or an uploader whose
    role was rewritten by a committed ``PATCH /users/{id}``. The 401-instead-
    of-403 failures were exactly that: get_current_user refuses inactive
    users, so a viewer left inactive in the database file fails every
    capability-gate test before the gate is even reached. Re-activating the
    user and restoring the canonical role makes the fixture's contract —
    "the demo viewer, active, with the viewer role" — true regardless of
    the database's history.
    """
    from app.db.seed import seed

    seed(db_session)
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()

    canonical_role = email.split("@")[0]  # "viewer@..." -> "viewer"
    if not user.is_active:
        user.is_active = True
    role = db_session.execute(select(Role).where(Role.name == canonical_role)).scalar_one_or_none()
    if role is not None:
        memberships = (
            db_session.execute(select(UserRole).where(UserRole.user_id == user.id)).scalars().all()
        )
        if not any(m.role_id == role.id for m in memberships):
            for membership in memberships:
                db_session.delete(membership)
            db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.flush()
    return user


@pytest.fixture
def admin_user(db_session: Session, organization: Organization) -> User:
    """Return the demo admin user."""
    return _demo_user(db_session, "admin@demo.docextract.ai")


@pytest.fixture
def viewer_user(db_session: Session, organization: Organization) -> User:
    """Return the demo viewer user."""
    return _demo_user(db_session, "viewer@demo.docextract.ai")


@pytest.fixture
def uploader_user(db_session: Session, organization: Organization) -> User:
    """Return the demo uploader user."""
    return _demo_user(db_session, "uploader@demo.docextract.ai")


@pytest.fixture
def other_uploader_user(db_session: Session, organization: Organization) -> User:
    """Return a second uploader in the same org (for scope tests)."""
    user = User(
        organization_id=organization.id,
        email="other-uploader@demo.docextract.ai",
        full_name="Other Uploader",
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    role = db_session.execute(select(Role).where(Role.name == "uploader")).scalar_one_or_none()
    if role is None:
        role = Role(name="uploader", description="Created by test fixture")
        db_session.add(role)
        db_session.flush()

    db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.flush()
    return user


@pytest.fixture
def reviewer_user(db_session: Session, organization: Organization) -> User:
    """Return the demo reviewer user (seeded get-or-create like the other
    demo users, so the suite works whether or not the Phase 3 seed ran)."""
    return _demo_user(db_session, "reviewer@demo.docextract.ai")


@pytest.fixture
def approved_doc(db_session: Session, organization: Organization) -> Document:
    """Create an approved document for testing."""
    import uuid

    from app.domain.enums import DocumentStatus

    doc = Document(
        organization_id=organization.id,
        file_name="approved.pdf",
        content_type="application/pdf",
        sha256=uuid.uuid4().hex,
        size_bytes=2048,
        storage_path="approved.pdf",
        status=DocumentStatus.APPROVED,
        page_count=1,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


@pytest.fixture
def pending_doc(db_session: Session, organization: Organization) -> Document:
    """Create a pending (needs-review) document for testing."""
    import uuid

    from app.domain.enums import DocumentStatus

    doc = Document(
        organization_id=organization.id,
        file_name="pending.pdf",
        content_type="application/pdf",
        sha256=uuid.uuid4().hex,
        size_bytes=2048,
        storage_path="pending.pdf",
        status=DocumentStatus.NEEDS_REVIEW,
        page_count=1,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


@pytest.fixture
def admin_token(create_test_token: Callable, admin_user: User) -> str:
    """Create a valid JWT token for the admin user."""
    return create_test_token(admin_user.email)


@pytest.fixture
def viewer_token(create_test_token: Callable, viewer_user: User) -> str:
    """Create a valid JWT token for the viewer user."""
    return create_test_token(viewer_user.email)


@pytest.fixture
def uploader_token(create_test_token: Callable, uploader_user: User) -> str:
    """Create a valid JWT token for the uploader user."""
    return create_test_token(uploader_user.email)


@pytest.fixture
def reviewer_token(create_test_token: Callable, reviewer_user: User) -> str:
    """Create a valid JWT token for the reviewer user."""
    return create_test_token(reviewer_user.email)


@pytest.fixture
def auth_header() -> Callable[[str], dict[str, str]]:
    """Return a helper that builds the Authorization header dict."""

    def _auth_header(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    return _auth_header
