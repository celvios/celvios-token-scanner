"""
Celvios Token Intelligence Scanner — Flask Application
Full dashboard + API routes.
"""
import asyncio
import json
import logging
import os
import threading
from datetime import datetime, timezone

from flask import Flask, render_template, request, jsonify
from apscheduler.schedulers.background import BackgroundScheduler

from config import config
from database import init_db, get_session, close_db
from models import (
    Protocol, ProtocolMetrics, TeamWallet, TeamIdentity,
    OpportunityScore, OutreachQueue, ScanRun, json_loads,
)
from scan_engine import scan_engine

# ── Logging setup ──────────────────────────────────────────
os.makedirs(config.LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(config.LOG_DIR, "scanner.log")),
    ],
)
logger = logging.getLogger(__name__)

# ── Flask app ──────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = config.FLASK_SECRET_KEY

# ── Scheduler ──────────────────────────────────────────────
scheduler = BackgroundScheduler()
scheduler.start()

# ── Helpers ────────────────────────────────────────────────

def _run_scan_in_thread():
    """Run the async scan engine in a background thread."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(scan_engine.run_full_scan())
    except Exception:
        logger.exception("Background scan failed")
    finally:
        loop.close()


# ══════════════════════════════════════════════════════════
# ROUTES — Dashboard
# ══════════════════════════════════════════════════════════

@app.route("/")
def dashboard():
    return render_template("dashboard.html")


# ══════════════════════════════════════════════════════════
# API — Scan
# ══════════════════════════════════════════════════════════

@app.route("/api/scan/run", methods=["POST"])
def run_scan():
    if scan_engine.is_running:
        return jsonify({"error": "Scan already running"}), 409
    thread = threading.Thread(target=_run_scan_in_thread, daemon=True)
    thread.start()
    return jsonify({"status": "started"})


@app.route("/api/scan/status")
def scan_status():
    session = get_session()
    try:
        last_run = session.query(ScanRun).order_by(ScanRun.id.desc()).first()
        return jsonify({
            "is_running": scan_engine.is_running,
            "progress": scan_engine.progress,
            "last_run": last_run.to_dict() if last_run else None,
        })
    finally:
        session.close()


# ══════════════════════════════════════════════════════════
# API — Opportunities
# ══════════════════════════════════════════════════════════

@app.route("/api/opportunities")
def get_opportunities():
    session = get_session()
    try:
        grade = request.args.get("grade")
        category = request.args.get("category")
        has_contact = request.args.get("has_contact")
        min_score = request.args.get("min_score", type=int, default=0)
        chain = request.args.get("chain")

        query = (
            session.query(OpportunityScore, Protocol)
            .join(Protocol, OpportunityScore.protocol_id == Protocol.id)
            .filter(OpportunityScore.opportunity_score >= min_score)
            .order_by(OpportunityScore.opportunity_score.desc())
        )

        if grade and grade != "ALL":
            query = query.filter(OpportunityScore.grade == grade)
        if category:
            query = query.filter(Protocol.category == category)
        if chain:
            query = query.filter(Protocol.chains.contains(chain))

        results = query.limit(200).all()

        opportunities = []
        for score, proto in results:
            # Get latest metrics
            metrics = (
                session.query(ProtocolMetrics)
                .filter_by(protocol_id=proto.id)
                .order_by(ProtocolMetrics.recorded_at.desc())
                .first()
            )
            # Get contact info
            identity = (
                session.query(TeamIdentity)
                .filter_by(protocol_id=proto.id)
                .order_by(TeamIdentity.followers.desc())
                .first()
            )
            # Get outreach
            outreach = (
                session.query(OutreachQueue)
                .filter_by(protocol_id=proto.id)
                .first()
            )

            if has_contact == "true" and not identity and not proto.twitter_handle:
                continue

            opportunities.append({
                "protocol": proto.to_dict(),
                "score": score.to_dict(),
                "metrics": metrics.to_dict() if metrics else {},
                "contact": identity.to_dict() if identity else None,
                "outreach": outreach.to_dict() if outreach else None,
            })

        return jsonify(opportunities)
    finally:
        session.close()


@app.route("/api/opportunities/<int:protocol_id>")
def get_opportunity_detail(protocol_id):
    session = get_session()
    try:
        proto = session.query(Protocol).get(protocol_id)
        if not proto:
            return jsonify({"error": "Protocol not found"}), 404

        metrics = (
            session.query(ProtocolMetrics)
            .filter_by(protocol_id=protocol_id)
            .order_by(ProtocolMetrics.recorded_at.desc())
            .first()
        )
        score = (
            session.query(OpportunityScore)
            .filter_by(protocol_id=protocol_id)
            .order_by(OpportunityScore.scored_at.desc())
            .first()
        )
        identities = session.query(TeamIdentity).filter_by(protocol_id=protocol_id).all()
        wallets = session.query(TeamWallet).filter_by(protocol_id=protocol_id).all()
        outreach = session.query(OutreachQueue).filter_by(protocol_id=protocol_id).all()

        return jsonify({
            "protocol": proto.to_dict(),
            "metrics": metrics.to_dict() if metrics else {},
            "score": score.to_dict() if score else {},
            "identities": [i.to_dict() for i in identities],
            "wallets": [w.to_dict() for w in wallets],
            "outreach": [o.to_dict() for o in outreach],
        })
    finally:
        session.close()


# ══════════════════════════════════════════════════════════
# API — Outreach
# ══════════════════════════════════════════════════════════

@app.route("/api/outreach")
def get_outreach():
    session = get_session()
    try:
        status_filter = request.args.get("status")
        query = (
            session.query(OutreachQueue, Protocol)
            .join(Protocol, OutreachQueue.protocol_id == Protocol.id)
            .order_by(OutreachQueue.created_at.desc())
        )
        if status_filter:
            query = query.filter(OutreachQueue.status == status_filter)

        results = query.limit(100).all()
        items = []
        for oq, proto in results:
            score = (
                session.query(OpportunityScore)
                .filter_by(protocol_id=proto.id)
                .first()
            )
            items.append({
                "outreach": oq.to_dict(),
                "protocol": proto.to_dict(),
                "score": score.to_dict() if score else {},
            })
        return jsonify(items)
    finally:
        session.close()


@app.route("/api/outreach/generate/<int:protocol_id>", methods=["POST"])
def generate_outreach(protocol_id):
    session = get_session()
    try:
        proto = session.query(Protocol).get(protocol_id)
        if not proto:
            return jsonify({"error": "Protocol not found"}), 404

        handle = proto.twitter_handle or "unknown"
        platform = "twitter"

        # Check for better contact
        identity = (
            session.query(TeamIdentity)
            .filter_by(protocol_id=protocol_id)
            .filter(TeamIdentity.platform.in_(["twitter", "farcaster"]))
            .order_by(TeamIdentity.followers.desc())
            .first()
        )
        if identity:
            handle = identity.handle
            platform = identity.platform

        from outreach.pitch_generator import PitchGenerator
        generator = PitchGenerator()

        loop = asyncio.new_event_loop()
        message = loop.run_until_complete(
            generator.generate_outreach(protocol_id, handle, platform)
        )
        loop.close()

        if not message:
            return jsonify({"error": "Failed to generate outreach"}), 500

        oq = OutreachQueue(
            protocol_id=protocol_id,
            target_handle=handle,
            target_platform=platform,
            outreach_message=message,
            status="pending",
        )
        session.add(oq)
        session.commit()

        return jsonify(oq.to_dict())
    finally:
        session.close()


@app.route("/api/outreach/<int:outreach_id>/status", methods=["POST"])
def update_outreach_status(outreach_id):
    session = get_session()
    try:
        data = request.json or {}
        oq = session.query(OutreachQueue).get(outreach_id)
        if not oq:
            return jsonify({"error": "Outreach not found"}), 404

        if "status" in data:
            oq.status = data["status"]
        if "notes" in data:
            oq.notes = data["notes"]
        if data.get("status") == "sent":
            oq.sent_at = datetime.now(timezone.utc).isoformat()
        if data.get("status") == "replied":
            oq.reply_received = datetime.now(timezone.utc).isoformat()

        session.commit()
        return jsonify(oq.to_dict())
    finally:
        session.close()


@app.route("/api/outreach/<int:outreach_id>/send", methods=["POST"])
def mark_sent(outreach_id):
    session = get_session()
    try:
        oq = session.query(OutreachQueue).get(outreach_id)
        if not oq:
            return jsonify({"error": "Not found"}), 404
        oq.status = "sent"
        oq.sent_at = datetime.now(timezone.utc).isoformat()
        session.commit()
        return jsonify(oq.to_dict())
    finally:
        session.close()


# ══════════════════════════════════════════════════════════
# API — Stats
# ══════════════════════════════════════════════════════════

@app.route("/api/stats")
def get_stats():
    session = get_session()
    try:
        total_protocols = session.query(Protocol).count()
        hot = session.query(OpportunityScore).filter_by(grade="HOT").count()
        warm = session.query(OpportunityScore).filter_by(grade="WARM").count()
        qualified = session.query(OpportunityScore).filter_by(grade="QUALIFIED").count()
        cold = session.query(OpportunityScore).filter_by(grade="COLD").count()
        with_contact = (
            session.query(TeamIdentity)
            .distinct(TeamIdentity.protocol_id)
            .count()
        )
        outreach_pending = session.query(OutreachQueue).filter_by(status="pending").count()
        outreach_sent = session.query(OutreachQueue).filter_by(status="sent").count()
        outreach_replied = session.query(OutreachQueue).filter_by(status="replied").count()

        last_scan = session.query(ScanRun).order_by(ScanRun.id.desc()).first()

        # Category breakdown
        from sqlalchemy import func
        categories = (
            session.query(Protocol.category, func.count(Protocol.id))
            .join(OpportunityScore, Protocol.id == OpportunityScore.protocol_id)
            .filter(OpportunityScore.grade.in_(["HOT", "WARM"]))
            .group_by(Protocol.category)
            .all()
        )

        return jsonify({
            "total_protocols": total_protocols,
            "grades": {"HOT": hot, "WARM": warm, "QUALIFIED": qualified, "COLD": cold},
            "with_contact": with_contact,
            "outreach": {"pending": outreach_pending, "sent": outreach_sent, "replied": outreach_replied},
            "last_scan": last_scan.to_dict() if last_scan else None,
            "categories": {cat: count for cat, count in categories},
        })
    finally:
        session.close()


# ══════════════════════════════════════════════════════════
# API — Settings
# ══════════════════════════════════════════════════════════

@app.route("/api/settings", methods=["GET"])
def get_settings():
    return jsonify({
        "min_tvl": config.MIN_TVL,
        "max_tvl": config.MAX_TVL,
        "min_price_decline": config.MIN_PRICE_DECLINE,
        "max_sell_pressure": config.MAX_SELL_PRESSURE,
        "exclude_categories": config.EXCLUDE_CATEGORIES,
        "schedule": _get_schedule_info(),
    })


@app.route("/api/settings", methods=["POST"])
def save_settings():
    data = request.json or {}
    if "min_tvl" in data:
        config.MIN_TVL = int(data["min_tvl"])
        scan_engine.SCAN_FILTERS["min_tvl"] = config.MIN_TVL
    if "max_tvl" in data:
        config.MAX_TVL = int(data["max_tvl"])
        scan_engine.SCAN_FILTERS["max_tvl"] = config.MAX_TVL
    if "min_price_decline" in data:
        config.MIN_PRICE_DECLINE = int(data["min_price_decline"])
        scan_engine.SCAN_FILTERS["min_price_decline"] = config.MIN_PRICE_DECLINE
    if "max_sell_pressure" in data:
        config.MAX_SELL_PRESSURE = int(data["max_sell_pressure"])
        scan_engine.SCAN_FILTERS["max_sell_pressure"] = config.MAX_SELL_PRESSURE

    # Schedule management
    schedule = data.get("schedule")
    if schedule:
        _update_schedule(schedule)

    return jsonify({"status": "saved"})


def _get_schedule_info():
    jobs = scheduler.get_jobs()
    if jobs:
        job = jobs[0]
        return {"enabled": True, "interval": str(job.trigger), "next_run": str(job.next_run_time)}
    return {"enabled": False, "interval": None, "next_run": None}


def _update_schedule(schedule_data):
    # Remove existing scheduled scans
    for job in scheduler.get_jobs():
        if job.id == "scheduled_scan":
            scheduler.remove_job("scheduled_scan")

    interval = schedule_data.get("interval", "daily")
    if interval == "none":
        return

    hours_map = {"daily": 24, "every_3_days": 72, "weekly": 168}
    hours = hours_map.get(interval, 24)

    scheduler.add_job(
        _run_scan_in_thread,
        "interval",
        hours=hours,
        id="scheduled_scan",
        replace_existing=True,
    )
    logger.info("Scheduled scan every %d hours", hours)


# ══════════════════════════════════════════════════════════
# Init + Run
# ══════════════════════════════════════════════════════════

@app.before_request
def _before():
    pass


@app.teardown_appcontext
def _teardown(exc):
    close_db()


if __name__ == "__main__":
    # Validate config
    warnings = config.validate()
    for w in warnings:
        logger.warning(w)

    # Init database
    init_db()

    # Create logs dir
    os.makedirs("logs", exist_ok=True)

    logger.info("Starting Celvios Token Intelligence Scanner on port %d", config.FLASK_PORT)
    app.run(
        host="0.0.0.0",
        port=config.FLASK_PORT,
        debug=config.DEBUG,
    )
