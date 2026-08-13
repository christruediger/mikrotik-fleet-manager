import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models.org import User
from app.routers import auth, orgs, sites, devices, discovery, vlans, firmware, topology, audit, staging, dashboard, rma, settings as settings_router, internal, wifi
from app.security import hash_password

logging.basicConfig(level=logging.INFO)
settings = get_settings()

app = FastAPI(title="MikroTik Fleet Manager API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # hinter nginx/Reverse-Proxy im Compose-Stack; für Produktion einschränken
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(orgs.router)
app.include_router(sites.router)
app.include_router(devices.router)
app.include_router(discovery.router)
app.include_router(vlans.router)
app.include_router(firmware.router)
app.include_router(topology.router)
app.include_router(audit.router)
app.include_router(staging.router)
app.include_router(dashboard.router)
app.include_router(rma.router)
app.include_router(settings_router.router)
app.include_router(internal.router)
app.include_router(wifi.router)


@app.on_event("startup")
def on_startup() -> None:
    # Tabellen anlegen (für Produktion: Alembic-Migrationen verwenden, siehe alembic/)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == settings.initial_admin_email).first()
        if not existing:
            admin = User(
                email=settings.initial_admin_email,
                hashed_password=hash_password(settings.initial_admin_password),
                full_name="Platform Admin",
                is_platform_admin=True,
                must_change_password=True,
            )
            db.add(admin)
            db.commit()
            logging.info("Initial platform admin '%s' angelegt.", settings.initial_admin_email)
    finally:
        db.close()


@app.get("/api/health")
def health():
    return {"status": "ok"}
