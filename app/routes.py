import os
import smtplib
import ssl
from email.message import EmailMessage
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from datetime import date, datetime, time, timezone, timedelta
from decimal import Decimal
import hashlib
import hmac
import secrets
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from app.passwords import check_password_hash, generate_password_hash, needs_rehash

from app.extensions import db
from app.auth_limits import limit_auth
from app.models import AuditLog, Booking, Resource, Tariff, User
from app.security import EncryptionConfigurationError, encrypt_text

import re
bp = Blueprint("main", __name__)

SEED_RESOURCES = [
    {
        "code": "ps5", "name": "PlayStation 5", "kind": "Приставки",
        "description": "Большой экран, удобные кресла и игры для компании.",
        "capacity_label": "До 4 игроков", "capacity_max": 4, "status": "available",
        "symbol": "🎮", "tag": "Популярное",
    },
    {
        "code": "xbox-series-x", "name": "Xbox Series X", "kind": "Приставки",
        "description": "Консоль для динамичных матчей и совместных приключений.",
        "capacity_label": "До 4 игроков", "capacity_max": 4, "status": "available",
        "symbol": "🕹️", "tag": "Для компании",
    },
    {
        "code": "dixit", "name": "Dixit", "kind": "Настольные игры",
        "description": "Ассоциативная игра с красивыми иллюстрациями.",
        "capacity_label": "3–6 игроков", "capacity_max": 6, "status": "available",
        "symbol": "🃏", "tag": "Для друзей",
    },
    {
        "code": "colonists", "name": "Колонизаторы", "kind": "Настольные игры",
        "description": "Стратегия, торговля и развитие собственного поселения.",
        "capacity_label": "3–4 игрока", "capacity_max": 4, "status": "available",
        "symbol": "🎲", "tag": "Стратегия",
    },
    {
        "code": "nintendo-switch", "name": "Nintendo Switch", "kind": "Приставки",
        "description": "Лёгкие соревнования и игры для любой компании.",
        "capacity_label": "До 4 игроков", "capacity_max": 4, "status": "maintenance",
        "symbol": "🎯", "tag": "Скоро",
    },
    {
        "code": "alias", "name": "Alias", "kind": "Настольные игры",
        "description": "Объясняйте слова и соревнуйтесь командами.",
        "capacity_label": "4–8 игроков", "capacity_max": 8, "status": "available",
        "symbol": "💬", "tag": "На компанию",
    },
]

SEED_TARIFFS = [
    {"code": "first", "name": "Первый час", "price_rub": Decimal("250.00"), "duration_minutes": 60},
    {"code": "evening", "name": "Весь вечер", "price_rub": Decimal("700.00"), "duration_minutes": 240},
]

ACTIVE_BOOKING_STATUSES = ("pending", "confirmed")

PASSWORD_RESET_SALT = "anticafe-password-reset-v1"
PASSWORD_RESET_DEFAULT_TTL = 3600


def _password_reset_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt=PASSWORD_RESET_SALT)


def _reset_fingerprint(user):
    return hmac.new(current_app.secret_key.encode("utf-8"), user.password_hash.encode("utf-8"), hashlib.sha256).hexdigest()


def _send_password_reset_email(user, reset_url):
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip() or os.getenv("SMTP_USER", "").strip()
    if not host or not sender:
        raise RuntimeError("SMTP_HOST и SMTP_FROM не настроены в .env")

    port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() in {"1", "true", "yes", "on"}
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() in {"1", "true", "yes", "on"}

    message = EmailMessage()
    message["Subject"] = "Восстановление пароля — Пауза"
    message["From"] = sender
    message["To"] = user.email
    message.set_content(
        "Для смены пароля перейдите по ссылке:\n\n"
        f"{reset_url}\n\n"
        "Ссылка действует ограниченное время (обычно 60 минут) и может быть использована только один раз. "
        "Если вы не запрашивали восстановление, просто проигнорируйте это письмо."
    )

    context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=20, context=context) as smtp:
            if smtp_user:
                smtp.login(smtp_user, smtp_password)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            smtp.ehlo()
            if use_tls:
                smtp.starttls(context=context)
                smtp.ehlo()
            if smtp_user:
                smtp.login(smtp_user, smtp_password)
            smtp.send_message(message)



def _as_utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@bp.app_template_filter("as_utc")
def _template_as_utc(value):
    return _as_utc(value)


def _venue_timezone():
    try:
        return ZoneInfo(current_app.config.get("APP_TIMEZONE", "Europe/Moscow"))
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError("Проверьте APP_TIMEZONE в .env: указана неизвестная временная зона.") from exc


def _get_resource_cards():
    resources = db.session.execute(select(Resource).order_by(Resource.id)).scalars().all()
    return [
        {
            "name": item.name,
            "kind": item.kind,
            "description": item.description,
            "capacity": item.capacity_label,
            "status": "На обслуживании" if item.status != "available" else "Свободна",
            "symbol": item.symbol,
            "tag": item.tag,
        }
        for item in resources
    ]


@bp.get("/")
def index():
    return render_template("index.html", page_title="Главная")


@bp.get("/catalog")
def catalog():
    try:
        resources = _get_resource_cards()
    except SQLAlchemyError:
        db.session.rollback()
        # The public visual page can still be viewed before the database is initialized.
        resources = [
            {"name": r["name"], "kind": r["kind"], "description": r["description"],
             "capacity": r["capacity_label"],
             "status": "На обслуживании" if r["status"] != "available" else "Свободна",
             "symbol": r["symbol"], "tag": r["tag"]}
            for r in SEED_RESOURCES
        ]
    return render_template("catalog.html", page_title="Игры и приставки", resources=resources)


@bp.get("/tariffs")
def tariffs():
    active_tariffs = db.session.execute(
        select(Tariff)
        .where(Tariff.is_active.is_(True))
        .order_by(Tariff.duration_minutes.asc(), Tariff.price_rub.asc())
    ).scalars().all()

    descriptions = {
        "first": "Для короткой встречи, знакомства с пространством и пары игровых партий.",
        "two_hours": "Для спокойной встречи с друзьями и нескольких игровых партий.",
        "three_hours": "Для продолжительного отдыха и совместных игр.",
        "evening": "Для тех, кто не хочет смотреть на часы и торопиться домой.",
        "five_hours": "Для большой игровой встречи и полноценного отдыха.",
        "day_pass": "Для целого дня в компании друзей и любимых игр.",
    }

    return render_template(
        "tariffs.html",
        page_title="Тарифы",
        tariffs=active_tariffs,
        tariff_descriptions=descriptions,
    )


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        limited = limit_auth("login", email, "login.html", "Вход")
        if limited is not None:
            return limited
        password = request.form.get("password", "")
        user = db.session.execute(
            select(User).where(User.email == email)
        ).scalar_one_or_none()

        if user is None or not user.is_active or not check_password_hash(user.password_hash, password):
            flash("Неверный email или пароль.", "error")
            return render_template("login.html", page_title="Вход"), 401

        if needs_rehash(user.password_hash):
            # Compare-and-swap prevents overwriting a concurrent password reset.
            from sqlalchemy import update
            old_hash = user.password_hash
            result = db.session.execute(update(User).where(
                User.id == user.id, User.password_hash == old_hash,
                User.is_active.is_(True),
            ).values(password_hash=generate_password_hash(password)))
            if result.rowcount != 1:
                db.session.rollback()
                return render_template("login.html", page_title="Вход"), 401
            db.session.commit()

        session.clear()
        session["user_id"] = user.id
        session["user_role"] = user.role
        flash("Вы успешно вошли в аккаунт.", "success")
        return redirect(url_for("main.index"))

    return render_template("login.html", page_title="Вход")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")

        if not name or len(name) > 80:
            flash("Укажи имя длиной от 1 до 80 символов.", "error")
            return render_template("register.html", page_title="Регистрация"), 400
        if not email or len(email) > 254 or "@" not in email:
            flash("Укажи корректный email.", "error")
            return render_template("register.html", page_title="Регистрация"), 400
        if len(password) < 8 or len(password) > 128:
            flash("Пароль должен содержать от 8 до 128 символов.", "error")
            return render_template("register.html", page_title="Регистрация"), 400
        if len(phone) > 32:
            flash("Номер телефона слишком длинный.", "error")
            return render_template("register.html", page_title="Регистрация"), 400

        existing = db.session.execute(
            select(User.id).where(User.email == email)
        ).scalar_one_or_none()
        if existing is not None:
            flash("Аккаунт с таким email уже существует. Войди в него.", "error")
            return render_template("register.html", page_title="Регистрация"), 409

        try:
            user = User(
                name=name,
                email=email,
                password_hash=generate_password_hash(password),
                phone_encrypted=encrypt_text(phone),
                role="customer",
                is_active=True,
            )
            db.session.add(user)
            db.session.commit()
        except EncryptionConfigurationError:
            db.session.rollback()
            flash("Не настроен ключ шифрования контактных данных. Обратись к администратору.", "error")
            return render_template("register.html", page_title="Регистрация"), 500
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Не удалось создать аккаунт")
            flash("Не удалось создать аккаунт. Проверь подключение к базе и попробуй ещё раз.", "error")
            return render_template("register.html", page_title="Регистрация"), 500

        session.clear()
        session["user_id"] = user.id
        session["user_role"] = user.role
        flash("Регистрация завершена. Добро пожаловать!", "success")
        return redirect(url_for("main.index"))

    return render_template("register.html", page_title="Регистрация")


@bp.post("/logout")
def logout():
    session.clear()
    flash("Ты вышел из аккаунта.", "success")
    return redirect(url_for("main.index"))


@bp.route("/booking", methods=["GET", "POST"])
def booking():
    errors = []
    submitted = None
    booking_id = None
    booking_saved = False
    selected_resource = request.args.get("resource", "")
    selected_tariff = request.args.get("tariff", "first")
    venue_tz = _venue_timezone()
    local_now = datetime.now(venue_tz)
    today = local_now.date().isoformat()

    try:
        available_resources = db.session.execute(
            select(Resource).where(Resource.status == "available").order_by(Resource.id)
        ).scalars().all()
        available_tariffs = db.session.execute(
            select(Tariff).where(Tariff.is_active.is_(True)).order_by(Tariff.id)
        ).scalars().all()
    except SQLAlchemyError:
        db.session.rollback()
        flash("База данных ещё не инициализирована. Выполните scripts/init_db.py.", "error")
        available_resources = []
        available_tariffs = []

    resources_by_name = {item.name: item for item in available_resources}
    tariffs_by_code = {item.code: item for item in available_tariffs}

    if request.method == "POST":
        selected_resource = request.form.get("resource", "").strip()
        selected_tariff = request.form.get("tariff", "first").strip()
        booking_date = request.form.get("booking_date", "").strip()
        start_time_raw = request.form.get("start_time", "").strip()
        end_time_raw = request.form.get("end_time", "").strip()
        guest_name = request.form.get("guest_name", "").strip()
        guests_count_raw = request.form.get("guests_count", "1").strip()
        note = request.form.get("note", "").strip()

        resource = resources_by_name.get(selected_resource)
        tariff = tariffs_by_code.get(selected_tariff)
        if resource is None:
            errors.append("Выбери доступный игровой ресурс из списка.")
        if tariff is None:
            errors.append("Выбери действующий тариф.")
        if not guest_name or len(guest_name) > 80:
            errors.append("Укажи имя длиной не более 80 символов.")
        if len(note) > 500:
            errors.append("Комментарий не должен превышать 500 символов.")

        try:
            guests_count = int(guests_count_raw)
            if not 1 <= guests_count <= 20:
                raise ValueError
            if resource is not None and guests_count > resource.capacity_max:
                errors.append(f"Для ресурса «{resource.name}» допускается не более {resource.capacity_max} гостей.")
        except ValueError:
            errors.append("Количество гостей должно быть целым числом от 1 до 20.")
            guests_count = 1

        try:
            chosen_date = datetime.strptime(booking_date, "%Y-%m-%d").date()
            start_time = time.fromisoformat(start_time_raw)
            end_time = time.fromisoformat(end_time_raw)
            if chosen_date < local_now.date():
                errors.append("Нельзя выбрать дату в прошлом.")
            if any(t.minute not in (0, 30) or t.second or t.microsecond or t.tzinfo is not None for t in (start_time, end_time)):
                raise ValueError("Invalid time slot")
            if start_time >= end_time:
                errors.append("Время окончания должно быть позже времени начала.")
            if start_time < time(10, 0) or end_time > time(23, 0):
                errors.append("Бронирование доступно ежедневно с 10:00 до 23:00.")
            start_local = datetime.combine(chosen_date, start_time, tzinfo=venue_tz)
            end_local = datetime.combine(chosen_date, end_time, tzinfo=venue_tz)
            if chosen_date == local_now.date() and start_local <= local_now:
                errors.append("Для сегодняшней даты выбери время в будущем.")
            if end_local <= start_local:
                errors.append("Интервал бронирования указан неверно.")
            if (
                end_local > start_local
                and tariff is not None
                and tariff.duration_minutes is not None
            ):
                actual_duration = int((end_local - start_local).total_seconds() // 60)
                if actual_duration != tariff.duration_minutes:
                    message = (
                        f"\u0422\u0430\u0440\u0438\u0444 \u00ab{tariff.name}\u00bb "
                        f"\u0440\u0430\u0441\u0441\u0447\u0438\u0442\u0430\u043d "
                        f"\u043d\u0430 {tariff.duration_minutes} "
                        f"\u043c\u0438\u043d.; "
                        f"\u0432\u044b\u0431\u0440\u0430\u043d\u043e "
                        f"{actual_duration} \u043c\u0438\u043d."
                    )
                    errors.append(message)

            start_utc = start_local.astimezone(timezone.utc)
            end_utc = end_local.astimezone(timezone.utc)
        except ValueError:
            errors.append("Проверь дату и время бронирования.")
            start_utc = end_utc = None

        if not errors and resource is not None and tariff is not None:
            try:
                # Revalidate and lock the tariff before creating a booking.
                # This prevents a tariff disabled concurrently from being used.
                locked_tariff = db.session.execute(
                    select(Tariff)
                    .where(Tariff.id == tariff.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                ).scalar_one_or_none()
                if locked_tariff is None or not locked_tariff.is_active:
                    errors.append("Этот тариф сейчас отключён. Выбери действующий тариф.")
                else:
                    tariff = locked_tariff
                    if tariff.duration_minutes is not None and (end_utc - start_utc).total_seconds() != tariff.duration_minutes * 60:
                        errors.append("Длительность тарифа изменилась. Выбери время заново.")

                # Lock the resource row before checking the interval. Concurrent
                # requests for the same resource are therefore processed serially.
                locked_resource = db.session.execute(
                    select(Resource).where(Resource.id == resource.id).with_for_update().execution_options(populate_existing=True)
                ).scalar_one_or_none()
                if locked_resource is None or locked_resource.status != "available":
                    errors.append("Этот игровой ресурс сейчас недоступен для бронирования.")
                elif guests_count > locked_resource.capacity_max:
                    errors.append("Количество гостей превышает вместимость ресурса.")
                else:
                    overlap = db.session.execute(
                        select(Booking.id).where(
                            Booking.resource_id == locked_resource.id,
                            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                            Booking.starts_at < end_utc,
                            Booking.ends_at > start_utc,
                        ).limit(1)
                    ).scalar_one_or_none()
                    if overlap is not None:
                        errors.append("Этот ресурс уже забронирован на выбранный интервал. Выбери другое время.")

                if not errors:
                    booking_record = Booking(
                        user_id=session.get("user_id"),
                        resource_id=locked_resource.id,
                        resource_name_snapshot=locked_resource.name,
                        starts_at=start_utc,
                        ends_at=end_utc,
                        guest_name_encrypted=encrypt_text(guest_name),
                        guests_count=guests_count,
                        note_encrypted=encrypt_text(note),
                        tariff_code=tariff.code,
                        tariff_name_snapshot=tariff.name,
                        tariff_price_snapshot=tariff.price_rub,
                        tariff_duration_snapshot=tariff.duration_minutes,
                        status="pending",
                    )
                    db.session.add(booking_record)
                    db.session.flush()
                    db.session.add(AuditLog(
                        actor_type="user" if session.get("user_id") else "guest",
                        action="BOOKING_CREATED",
                        entity_type="booking",
                        entity_id=booking_record.id,
                        details={"resource": locked_resource.code, "status": "pending"},
                    ))
                    db.session.commit()
                    booking_id = booking_record.id
                    booking_saved = True
                    submitted = {
                        "guest_name": guest_name,
                        "resource": locked_resource.name,
                        "booking_date": booking_date,
                        "start_time": start_time_raw,
                        "end_time": end_time_raw,
                        "guests_count": guests_count,
                        "tariff": f"{tariff.name} — {tariff.price_rub} ₽",
                    }
            except EncryptionConfigurationError as exc:
                db.session.rollback()
                errors.append(str(exc))
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Не удалось сохранить бронирование")
                errors.append("Не удалось сохранить заявку. Проверь подключение к PostgreSQL и повтори попытку.")
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Ошибка при сохранении бронирования")
                errors.append("Произошла внутренняя ошибка при сохранении заявки.")

    tariff_labels = {
        item.code: f"{item.name} — {item.price_rub} ₽" for item in available_tariffs
    }
    selected_resource_name = selected_resource
    return render_template(
        "booking.html",
        page_title="Бронирование",
        resources=available_resources,
        tariffs=tariff_labels,
        selected_resource=selected_resource_name,
        selected_tariff=selected_tariff,
        today=today,
        errors=errors,
        submitted=submitted,
        booking_id=booking_id,
        booking_saved=booking_saved,
    )



@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        limited = limit_auth("reset", email, "forgot_password.html", "Восстановление пароля")
        if limited is not None:
            return limited
        if email and len(email) <= 254:
            user = db.session.execute(
                select(User).where(func.lower(User.email) == email)
            ).scalar_one_or_none()
            if user is not None and user.is_active:
                token = _password_reset_serializer().dumps({
                    "user_id": user.id,
                    "fingerprint": _reset_fingerprint(user),
                })
                reset_url = url_for("main.reset_password", token=token, _external=True)
                try:
                    mode = os.getenv("PASSWORD_RESET_MODE", "console").strip().lower()

                    if mode == "console":
                        if not (current_app.debug or current_app.testing):
                            raise RuntimeError(
                                "Локальный вывод ссылки разрешён только в режиме DEBUG/TESTING"
                            )

                        print("\n========== ЛОКАЛЬНОЕ ВОССТАНОВЛЕНИЕ ПАРОЛЯ ==========")
                        print(f"Аккаунт: {user.email}")
                        print(f"Ссылка: {reset_url}")
                        print("Ссылка одноразовая и действует ограниченное время.")
                        print("=====================================================\n")

                        current_app.logger.warning(
                            "Локальная ссылка восстановления создана для %s",
                            user.email,
                        )

                    elif mode == "smtp":
                        _send_password_reset_email(user, reset_url)

                    else:
                        raise RuntimeError(
                            "PASSWORD_RESET_MODE должен быть console или smtp"
                        )
                except Exception:
                    current_app.logger.exception("Не удалось отправить письмо для сброса пароля")
        # Не раскрываем, существует ли указанный email.
        flash("Если активный аккаунт с таким email существует, инструкция по восстановлению будет отправлена.", "success")
        return redirect(url_for("main.login"))

    return render_template("forgot_password.html", page_title="Восстановление пароля")


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        ttl = int(os.getenv("PASSWORD_RESET_TOKEN_TTL", str(PASSWORD_RESET_DEFAULT_TTL)))
        payload = _password_reset_serializer().loads(token, max_age=ttl)
        user_id = int(payload.get("user_id"))
        fingerprint = payload.get("fingerprint")
    except (BadSignature, SignatureExpired, ValueError, TypeError, AttributeError):
        flash("Ссылка восстановления недействительна или устарела. Запроси новую.", "error")
        return redirect(url_for("main.forgot_password"))

    user = db.session.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if user is None or not user.is_active or not isinstance(fingerprint, str) or not hmac.compare_digest(_reset_fingerprint(user), fingerprint):
        flash("Ссылка восстановления уже использована или недействительна. Запроси новую.", "error")
        return redirect(url_for("main.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        if len(password) < 8 or len(password) > 128:
            flash("Пароль должен содержать от 8 до 128 символов.", "error")
        elif password != password_confirm:
            flash("Пароли не совпадают.", "error")
        else:
            try:
                user.password_hash = generate_password_hash(password)
                db.session.add(AuditLog(
                    actor_type="user",
                    action="PASSWORD_RESET",
                    entity_type="user",
                    entity_id=user.id,
                    details={"method": "email"},
                ))
                db.session.commit()
                session.clear()
                flash("Пароль успешно изменён. Теперь войди с новым паролем.", "success")
                return redirect(url_for("main.login"))
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Не удалось сохранить новый пароль пользователя #%s", user.id)
                flash("Не удалось сохранить новый пароль. Попробуй ещё раз.", "error")

    return render_template("reset_password.html", page_title="Новый пароль", token=token)


@bp.post("/account/bookings/<int:booking_id>/cancel")
def cancel_own_booking(booking_id):
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт, чтобы отменить бронирование.", "error")
        return redirect(url_for("main.login"))

    try:
        booking = db.session.execute(
            select(Booking).where(
                Booking.id == booking_id,
                Booking.user_id == user.id,
            ).with_for_update()
        ).scalar_one_or_none()
        if booking is None:
            flash("Бронирование не найдено.", "error")
            return redirect(url_for("main.account"))
        if booking.status not in ACTIVE_BOOKING_STATUSES:
            flash("Это бронирование уже нельзя отменить.", "error")
            return redirect(url_for("main.account"))
        now_utc = datetime.now(timezone.utc)
        if _as_utc(booking.starts_at) <= now_utc:
            flash("Начавшееся бронирование нельзя отменить через личный кабинет.", "error")
            return redirect(url_for("main.account"))

        previous_status = booking.status
        booking.status = "cancelled"
        db.session.add(AuditLog(
            actor_type="user",
            action="BOOKING_CANCELLED_BY_CUSTOMER",
            entity_type="booking",
            entity_id=booking.id,
            details={"user_id": user.id, "previous_status": previous_status},
        ))
        db.session.commit()
        flash(f"Бронирование №{booking.id} отменено.", "success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось отменить бронирование #%s", booking_id)
        flash("Не удалось отменить бронирование. Попробуй ещё раз.", "error")
    return redirect(url_for("main.account"))


@bp.post("/account/profile")
def update_account_profile():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт, чтобы изменить профиль.", "error")
        return redirect(url_for("main.login"))

    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()

    if not name or len(name) > 80:
        flash("Имя должно содержать от 1 до 80 символов.", "error")
        return redirect(url_for("main.account"))
    if len(phone) > 32:
        flash("Номер телефона не должен превышать 32 символа.", "error")
        return redirect(url_for("main.account"))

    try:
        name_changed = user.name != name
        user.name = name
        phone_changed = bool(phone)
        # Пустое поле означает «оставить сохранённый номер без изменений».
        # Введённый номер шифруется тем же механизмом, что и при регистрации.
        if phone_changed:
            user.phone_encrypted = encrypt_text(phone)

        db.session.add(AuditLog(
            actor_type="user",
            action="ACCOUNT_PROFILE_UPDATED",
            entity_type="user",
            entity_id=user.id,
            details={"name_changed": name_changed, "phone_updated": phone_changed},
        ))
        db.session.commit()
        flash("Данные профиля сохранены.", "success")
    except EncryptionConfigurationError as exc:
        db.session.rollback()
        current_app.logger.exception("Не удалось зашифровать телефон пользователя #%s", user.id)
        flash("Не удалось сохранить телефон: проверь ключ шифрования в .env.", "error")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось обновить профиль пользователя #%s", user.id)
        flash("Не удалось сохранить профиль. Попробуй ещё раз.", "error")

    return redirect(url_for("main.account"))


@bp.get("/account")
def account():
    user_id = session.get("user_id")
    if not user_id:
        flash("Войди в аккаунт, чтобы открыть личный кабинет.", "error")
        return redirect(url_for("main.login"))

    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        session.clear()
        flash("Аккаунт недоступен. Войди снова.", "error")
        return redirect(url_for("main.login"))

    all_bookings = db.session.execute(
        select(Booking)
        .where(Booking.user_id == user.id)
        .order_by(Booking.starts_at.desc(), Booking.id.desc())
    ).scalars().all()

    now_utc = datetime.now(timezone.utc)
    bookings = [
        booking for booking in all_bookings
        if booking.status in ACTIVE_BOOKING_STATUSES and _as_utc(booking.ends_at) >= now_utc
    ]
    history_bookings = [
        booking for booking in all_bookings
        if not (booking.status in ACTIVE_BOOKING_STATUSES and _as_utc(booking.ends_at) >= now_utc)
    ]
    bookings.sort(key=lambda item: item.starts_at)
    history_bookings.sort(key=lambda item: item.starts_at, reverse=True)

    return render_template(
        "account.html",
        page_title="Личный кабинет",
        user=user,
        bookings=bookings,
        history_bookings=history_bookings,
        now_utc=now_utc,
    )
@bp.post("/staff/bookings/<int:booking_id>/<action>")
def staff_booking_action(booking_id, action):
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.is_active or user.role not in ("employee", "admin"):
        session.clear()
        flash("Недостаточно прав для управления бронированиями.", "error")
        return redirect(url_for("main.login"))


    transitions = {
        "confirm": (("pending",), "confirmed", "BOOKING_CONFIRMED", "Бронирование подтверждено."),
        "reject": (("pending",), "rejected", "BOOKING_REJECTED", "Заявка отклонена."),
        "complete": (("confirmed",), "completed", "BOOKING_COMPLETED", "Посещение завершено."),
        "cancel": (("pending", "confirmed"), "cancelled", "BOOKING_CANCELLED", "Бронирование отменено."),
    }
    transition = transitions.get(action)
    if transition is None:
        flash("Неизвестное действие.", "error")
        return redirect(url_for("main.staff"))

    allowed_from, new_status, audit_action, success_message = transition
    try:
        booking = db.session.execute(
            select(Booking).where(Booking.id == booking_id).with_for_update()
        ).scalar_one_or_none()
        if booking is None:
            flash("Бронирование не найдено.", "error")
            return redirect(url_for("main.staff"))
        if booking.status not in allowed_from:
            flash("Это действие недоступно для текущего статуса бронирования.", "error")
            return redirect(url_for("main.staff"))

        old_status = booking.status
        booking.status = new_status
        db.session.add(AuditLog(
            actor_type="user",
            action=audit_action,
            entity_type="booking",
            entity_id=booking.id,
            details={"from": old_status, "to": new_status, "staff_user_id": user.id},
        ))
        db.session.commit()
        flash(success_message, "success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось изменить статус бронирования #%s", booking_id)
        flash("Не удалось сохранить изменение. Проверь журнал сервера.", "error")

    return redirect(url_for("main.staff"))


@bp.post("/staff/resources/<int:resource_id>/<action>")
def staff_resource_action(resource_id, action):
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None

    if user is None or not user.is_active or user.role not in ("employee", "admin"):
        session.clear()
        flash("Недостаточно прав для управления ресурсами.", "error")
        return redirect(url_for("main.login"))

    transitions = {
        "maintenance": ("available", "maintenance", "RESOURCE_SENT_TO_MAINTENANCE", "Ресурс переведён на обслуживание."),
        "restore": ("maintenance", "available", "RESOURCE_RESTORED", "Ресурс снова доступен для бронирования."),
    }
    transition = transitions.get(action)
    if transition is None:
        flash("Неизвестное действие с ресурсом.", "error")
        return redirect(url_for("main.staff"))

    expected_status, new_status, audit_action, success_message = transition
    try:
        resource = db.session.execute(
            select(Resource).where(Resource.id == resource_id).with_for_update()
        ).scalar_one_or_none()
        if resource is None:
            flash("Ресурс не найден.", "error")
            return redirect(url_for("main.staff"))
        if resource.status != expected_status:
            flash("Статус ресурса уже изменился. Обнови панель.", "error")
            return redirect(url_for("main.staff"))

        old_status = resource.status
        resource.status = new_status
        db.session.add(AuditLog(
            actor_type="user",
            action=audit_action,
            entity_type="resource",
            entity_id=resource.id,
            details={"from": old_status, "to": new_status, "staff_user_id": user.id},
        ))
        db.session.commit()
        flash(success_message, "success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось изменить состояние ресурса #%s", resource_id)
        flash("Не удалось сохранить состояние ресурса. Проверь журнал сервера.", "error")

    return redirect(url_for("main.staff"))


@bp.route("/staff/users", methods=["GET", "POST"])
def staff_users():
    admin_id = session.get("user_id")
    admin = db.session.get(User, admin_id) if admin_id else None
    if admin is None or not admin.is_active:
        session.clear()
        flash("Войди в аккаунт администратора.", "error")
        return redirect(url_for("main.login"))
    if admin.role != "admin":
        flash("Управление пользователями доступно только администратору.", "error")
        return redirect(url_for("main.staff"))

    if request.method == "POST":
        action = request.form.get("action", "").strip()
        target_id = request.form.get("user_id", type=int)
        if not target_id:
            flash("Не выбран пользователь.", "error")
            return redirect(url_for("main.staff_users"))

        try:
            target = db.session.execute(
                select(User).where(User.id == target_id).with_for_update()
            ).scalar_one_or_none()
            if target is None:
                flash("Пользователь не найден.", "error")
                return redirect(url_for("main.staff_users"))
            if target.id == admin.id:
                flash("Нельзя изменять собственную роль или блокировать собственный аккаунт.", "error")
                return redirect(url_for("main.staff_users"))

            if action == "set_role":
                new_role = request.form.get("role", "").strip().lower()
                if new_role not in {"customer", "employee", "admin"}:
                    flash("Недопустимая роль.", "error")
                    return redirect(url_for("main.staff_users"))
                if target.role == "admin" and target.is_active and new_role != "admin":
                    active_admins = db.session.scalar(
                        select(func.count(User.id)).where(
                            User.role == "admin", User.is_active.is_(True)
                        )
                    ) or 0
                    if active_admins <= 1:
                        flash("Нельзя снять роль последнего активного администратора.", "error")
                        return redirect(url_for("main.staff_users"))
                old_role = target.role
                target.role = new_role
                db.session.add(AuditLog(
                    actor_type="admin",
                    action="USER_ROLE_CHANGED",
                    entity_type="user",
                    entity_id=target.id,
                    details={"admin_user_id": admin.id, "from": old_role, "to": new_role},
                ))
                db.session.commit()
                flash("Роль пользователя обновлена.", "success")

            elif action in {"deactivate", "activate"}:
                if action == "deactivate" and target.is_active and target.role == "admin":
                    active_admins = db.session.scalar(
                        select(func.count(User.id)).where(
                            User.role == "admin", User.is_active.is_(True)
                        )
                    ) or 0
                    if active_admins <= 1:
                        flash("Нельзя заблокировать последнего активного администратора.", "error")
                        return redirect(url_for("main.staff_users"))
                old_active = target.is_active
                target.is_active = action == "activate"
                audit_action = "USER_ACTIVATED" if target.is_active else "USER_DEACTIVATED"
                db.session.add(AuditLog(
                    actor_type="admin",
                    action=audit_action,
                    entity_type="user",
                    entity_id=target.id,
                    details={"admin_user_id": admin.id, "was_active": old_active, "is_active": target.is_active},
                ))
                db.session.commit()
                flash("Аккаунт активирован." if target.is_active else "Аккаунт заблокирован.", "success")
            else:
                flash("Неизвестное действие.", "error")

        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Не удалось изменить пользователя #%s", target_id)
            flash("Не удалось сохранить изменения пользователя.", "error")

        return redirect(url_for("main.staff_users"))

    users = db.session.execute(
        select(User).order_by(User.created_at.desc(), User.id.desc())
    ).scalars().all()
    active_admin_count = db.session.scalar(
        select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))
    ) or 0
    employee_count = db.session.scalar(
        select(func.count(User.id)).where(User.role == "employee", User.is_active.is_(True))
    ) or 0
    return render_template(
        "staff_users.html",
        page_title="Управление пользователями",
        users=users,
        admin_user_id=admin.id,
        active_admin_count=active_admin_count,
        employee_count=employee_count,
    )


@bp.route("/staff/tariffs", methods=["GET", "POST"])
def staff_tariffs():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт администратора.", "error")
        return redirect(url_for("main.login"))
    if user.role != "admin":
        flash("Управление тарифами доступно только администратору.", "error")
        return redirect(url_for("main.staff"))

    if request.method == "POST":
        code = request.form.get("code", "").strip().lower()
        name = request.form.get("name", "").strip()
        price_raw = request.form.get("price_rub", "").strip().replace(",", ".")
        duration_raw = request.form.get("duration_minutes", "").strip()
        errors = []

        if not re.fullmatch(r"[a-z0-9_-]{1,30}", code):
            errors.append("Код: только латинские буквы, цифры, дефис и подчёркивание (до 30 символов).")
        if not name or len(name) > 120:
            errors.append("Название тарифа должно содержать от 1 до 120 символов.")
        try:
            price = Decimal(price_raw)
            if not price.is_finite() or price <= 0 or price > Decimal("1000000"):
                raise ValueError
        except Exception:
            price = None
            errors.append("Цена должна быть положительным числом не более 1 000 000.")
        try:
            duration = int(duration_raw) if duration_raw else None
            if duration is not None and not 1 <= duration <= 1440:
                raise ValueError
        except ValueError:
            duration = None
            errors.append("Длительность должна быть от 1 до 1440 минут или пустой.")

        existing = db.session.execute(
            select(Tariff.id).where(Tariff.code == code)
        ).scalar_one_or_none() if code else None
        if existing is not None:
            errors.append("Тариф с таким кодом уже существует.")

        if errors:
            for error in errors:
                flash(error, "error")
        else:
            try:
                tariff = Tariff(
                    code=code,
                    name=name,
                    price_rub=price,
                    duration_minutes=duration,
                    is_active=True,
                )
                db.session.add(tariff)
                db.session.flush()
                db.session.add(AuditLog(
                    actor_type="user",
                    action="TARIFF_CREATED",
                    entity_type="tariff",
                    entity_id=tariff.id,
                    details={"code": tariff.code, "name": tariff.name, "price_rub": str(tariff.price_rub)},
                ))
                db.session.commit()
                flash("Тариф создан.", "success")
                return redirect(url_for("main.staff_tariffs"))
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Не удалось создать тариф")
                flash("Не удалось создать тариф. Проверь журнал приложения.", "error")

    tariffs = db.session.execute(
        select(Tariff).order_by(Tariff.is_active.desc(), Tariff.duration_minutes.asc().nullslast(), Tariff.name)
    ).scalars().all()
    return render_template(
        "staff_tariffs.html",
        page_title="Управление тарифами",
        tariffs=tariffs,
    )


@bp.post("/staff/tariffs/<int:tariff_id>/save")
def staff_tariff_save(tariff_id):
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт администратора.", "error")
        return redirect(url_for("main.login"))
    if user.role != "admin":
        flash("Управление тарифами доступно только администратору.", "error")
        return redirect(url_for("main.staff"))

    tariff = db.session.get(Tariff, tariff_id)
    if tariff is None:
        flash("Тариф не найден.", "error")
        return redirect(url_for("main.staff_tariffs"))

    name = request.form.get("name", "").strip()
    price_raw = request.form.get("price_rub", "").strip().replace(",", ".")
    duration_raw = request.form.get("duration_minutes", "").strip()
    try:
        price = Decimal(price_raw)
        if not name or len(name) > 120 or not price.is_finite() or price <= 0 or price > Decimal("1000000"):
            raise ValueError
        duration = int(duration_raw) if duration_raw else None
        if duration is not None and not 1 <= duration <= 1440:
            raise ValueError
    except Exception:
        flash("Проверь название, цену и длительность тарифа.", "error")
        return redirect(url_for("main.staff_tariffs"))

    old_values = {
        "name": tariff.name,
        "price_rub": str(tariff.price_rub),
        "duration_minutes": tariff.duration_minutes,
    }
    try:
        tariff.name = name
        tariff.price_rub = price
        tariff.duration_minutes = duration
        db.session.add(AuditLog(
            actor_type="user",
            action="TARIFF_UPDATED",
            entity_type="tariff",
            entity_id=tariff.id,
            details={"before": old_values, "after": {"name": name, "price_rub": str(price), "duration_minutes": duration}},
        ))
        db.session.commit()
        flash("Изменения тарифа сохранены.", "success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось обновить тариф")
        flash("Не удалось сохранить изменения тарифа.", "error")
    return redirect(url_for("main.staff_tariffs"))


@bp.post("/staff/tariffs/<int:tariff_id>/toggle")
def staff_tariff_toggle(tariff_id):
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт администратора.", "error")
        return redirect(url_for("main.login"))
    if user.role != "admin":
        flash("Управление тарифами доступно только администратору.", "error")
        return redirect(url_for("main.staff"))

    tariff = db.session.get(Tariff, tariff_id)
    if tariff is None:
        flash("Тариф не найден.", "error")
        return redirect(url_for("main.staff_tariffs"))
    try:
        tariff.is_active = not tariff.is_active
        action = "TARIFF_ACTIVATED" if tariff.is_active else "TARIFF_DEACTIVATED"
        db.session.add(AuditLog(
            actor_type="user",
            action=action,
            entity_type="tariff",
            entity_id=tariff.id,
            details={"code": tariff.code, "is_active": tariff.is_active},
        ))
        db.session.commit()
        flash("Тариф включён." if tariff.is_active else "Тариф отключён.", "success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось изменить статус тарифа")
        flash("Не удалось изменить статус тарифа.", "error")
    return redirect(url_for("main.staff_tariffs"))


# ADMIN_AUDIT_ROUTE_V1
@bp.get("/staff/audit")
def staff_audit():
    """Show recent audit events to active administrators only."""
    import json

    user_id = session.get("user_id")
    admin = db.session.get(User, user_id) if user_id else None
    if admin is None or not admin.is_active:
        session.clear()
        flash("Войди в аккаунт администратора.", "error")
        return redirect(url_for("main.login"))
    if admin.role != "admin":
        flash("Журнал аудита доступен только администратору.", "error")
        return redirect(url_for("main.staff"))

    try:
        audit_events = db.session.execute(
            select(AuditLog)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(200)
        ).scalars().all()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Не удалось загрузить журнал аудита")
        flash("Не удалось загрузить журнал аудита. Проверь журнал сервера.", "error")
        audit_events = []

    venue_tz = _venue_timezone()
    action_labels = {
        "BOOKING_CREATED": "Создано бронирование",
        "BOOKING_CONFIRMED": "Бронирование подтверждено",
        "BOOKING_REJECTED": "Бронирование отклонено",
        "BOOKING_COMPLETED": "Посещение завершено",
        "BOOKING_CANCELLED": "Бронирование отменено сотрудником",
        "BOOKING_CANCELLED_BY_CUSTOMER": "Бронирование отменено клиентом",
        "ACCOUNT_PROFILE_UPDATED": "Профиль обновлён",
        "PASSWORD_RESET": "Пароль изменён через восстановление",
        "RESOURCE_SENT_TO_MAINTENANCE": "Ресурс отправлен на обслуживание",
        "RESOURCE_RESTORED": "Ресурс возвращён в работу",
        "USER_ROLE_CHANGED": "Изменена роль пользователя",
        "USER_ACTIVATED": "Аккаунт активирован",
        "USER_DEACTIVATED": "Аккаунт заблокирован",
        "TARIFF_CREATED": "Создан тариф",
        "TARIFF_UPDATED": "Изменён тариф",
        "TARIFF_ACTIVATED": "Тариф включён",
        "TARIFF_DEACTIVATED": "Тариф отключён",
    }
    actor_labels = {"admin": "Администратор", "user": "Пользователь / сотрудник", "guest": "Гость"}
    entity_labels = {"booking": "Бронирование", "user": "Пользователь", "resource": "Игровой ресурс", "tariff": "Тариф"}

    rows = []
    for event in audit_events:
        created_at = event.created_at
        if created_at is not None:
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            created_at = created_at.astimezone(venue_tz)
        details = event.details if isinstance(event.details, (dict, list)) else (event.details or {})
        rows.append({
            "id": event.id,
            "created_at": created_at,
            "actor": actor_labels.get(event.actor_type, event.actor_type or "—"),
            "action": event.action,
            "action_label": action_labels.get(event.action, event.action or "Неизвестное действие"),
            "entity": entity_labels.get(event.entity_type, event.entity_type or "—"),
            "entity_id": event.entity_id,
            "details_text": json.dumps(details, ensure_ascii=False, indent=2, default=str),
        })

    return render_template(
        "staff_audit.html",
        page_title="Журнал аудита",
        audit_rows=rows,
        displayed_count=len(rows),
    )


@bp.get("/staff")
def staff():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None

    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт сотрудника.", "error")
        return redirect(url_for("main.login"))

    if user.role not in ("employee", "admin"):
        flash("У тебя нет доступа к панели сотрудника.", "error")
        return redirect(url_for("main.index"))

    now_utc = datetime.now(timezone.utc)
    venue_tz = _venue_timezone()
    local_now = now_utc.astimezone(venue_tz)

    day_start = datetime.combine(
        local_now.date(), time.min, tzinfo=venue_tz
    ).astimezone(timezone.utc)
    next_day_start = datetime.combine(
        local_now.date() + timedelta(days=1), time.min, tzinfo=venue_tz
    ).astimezone(timezone.utc)

    resources = db.session.execute(
        select(Resource).order_by(Resource.name)
    ).scalars().all()

    day_end = day_start + timedelta(days=1)

    today_bookings = db.session.execute(
        select(Booking)
        .where(
            Booking.starts_at >= day_start,
            Booking.starts_at < day_end,
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        )
        .order_by(Booking.starts_at)
    ).scalars().all()

    occupied_resource_ids = set(db.session.execute(
        select(Booking.resource_id).where(
            Booking.status == "confirmed",
            Booking.starts_at <= now_utc,
            Booking.ends_at > now_utc,
        )
    ).scalars().all())
    active_visits = len(occupied_resource_ids)

    pending_count = db.session.scalar(
        select(func.count(Booking.id)).where(Booking.status == "pending")
    ) or 0

    status_labels = {
        "pending": "Ожидает подтверждения",
        "confirmed": "Подтверждено",
        "completed": "Завершено",
        "cancelled": "Отменено",
        "rejected": "Отклонено",
    }

    booking_rows = []
    for booking in today_bookings:
        booking_rows.append({
            "id": booking.id,
            "resource": booking.resource_name_snapshot,
            "tariff": booking.tariff_name_snapshot,
            "guests_count": booking.guests_count,
            "start_time": booking.starts_at.astimezone(venue_tz).strftime("%H:%M"),
            "end_time": booking.ends_at.astimezone(venue_tz).strftime("%H:%M"),
            "status": booking.status,
            "status_label": status_labels.get(booking.status, booking.status),
        })

    resource_rows = []
    for resource in resources:
        if resource.status == "maintenance":
            resource_status_label = "Обслуживание"
            resource_status_class = "repair"
        elif resource.id in occupied_resource_ids:
            resource_status_label = "Занята"
            resource_status_class = "occupied"
        elif resource.status == "available":
            resource_status_label = "Свободна"
            resource_status_class = "available"
        else:
            resource_status_label = "Недоступна"
            resource_status_class = "occupied"

        resource_rows.append({
            "id": resource.id,
            "db_status": resource.status,
            "name": resource.name,
            "kind": resource.kind,
            "capacity": resource.capacity_label,
            "symbol": resource.symbol,
            "status_label": resource_status_label,
            "status_class": resource_status_class,
        })

    available_resources_count = sum(
        1 for resource in resources
        if resource.status == "available" and resource.id not in occupied_resource_ids
    )

    return render_template(
        "staff.html",
        is_admin=(user.role == "admin"),
        page_title="Панель сотрудника",
        today_bookings=booking_rows,
        resources=resource_rows,
        active_visits=active_visits,
        today_bookings_count=len(booking_rows),
        pending_count=pending_count,
        available_resources_count=available_resources_count,
        total_resources_count=len(resources),
    )

@bp.get("/staff/history")
def staff_history():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None

    if user is None or not user.is_active:
        session.clear()
        flash("Войди в аккаунт сотрудника.", "error")
        return redirect(url_for("main.login"))

    if user.role not in ("employee", "admin"):
        flash("У тебя нет доступа к истории бронирований.", "error")
        return redirect(url_for("main.index"))

    venue_tz = _venue_timezone()
    bookings = db.session.execute(
        select(Booking).order_by(Booking.created_at.desc(), Booking.id.desc()).limit(100)
    ).scalars().all()

    status_labels = {
        "pending": "Ожидает подтверждения",
        "confirmed": "Подтверждено",
        "completed": "Завершено",
        "cancelled": "Отменено",
        "rejected": "Отклонено",
    }

    history_rows = []
    for booking in bookings:
        start_local = booking.starts_at.astimezone(venue_tz)
        end_local = booking.ends_at.astimezone(venue_tz)
        history_rows.append({
            "id": booking.id,
            "resource": booking.resource_name_snapshot,
            "tariff": booking.tariff_name_snapshot,
            "guests_count": booking.guests_count,
            "starts_at": start_local,
            "ends_at": end_local,
            "status": booking.status,
            "status_label": status_labels.get(booking.status, booking.status),
            "created_at": booking.created_at.astimezone(venue_tz),
        })

    return render_template(
        "staff_history.html",
        page_title="История бронирований",
        history_rows=history_rows,
    )

