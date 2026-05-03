from flask import Flask, request, session, redirect, g, render_template
import mysql.connector, os, html

app = Flask(__name__)
app.secret_key = os.urandom(24)

DB = dict(host="localhost", user="root", password="", database="disaster_management")

ROLES = {
    "shelteradmin": "Shelter Admin",
    "medicaladmin": "Medical Admin",
    "rescuer": "Rescuer",
    "normal_user": "Normal User",
}

FEED_LABELS = {
    "post": "Community Post",
    "disaster": "Disaster",
    "missing": "Missing Person",
    "victim": "Victim",
}


def db():
    if "db" not in g:
        g.db = mysql.connector.connect(**DB)
        g.db.autocommit = True

    return g.db


@app.teardown_appcontext
def close_db(e=None):
    conn = g.pop("db", None)

    if conn:
        conn.close()


def rows(sql, params=()):
    cur = db().cursor(dictionary=True)
    cur.execute(sql, params)

    return cur.fetchall()


def run(sql, params=()):
    cur = db().cursor()
    cur.execute(sql, params)

    return cur.lastrowid


def esc(s):
    return html.escape(str(s or ""))


def get_or_create(table, id_col, name_col, name):
    name = name.strip()

    if not name:
        return None

    result = rows(f"SELECT {id_col} FROM {table} WHERE {name_col}=%s LIMIT 1", (name,))

    if result:
        return result[0][id_col]

    else:
        return run(f"INSERT INTO {table} ({name_col}) VALUES (%s)", (name,))


def location_id(name):
    return get_or_create("location", "location_id", "place_name", name)


def disaster_type_id(name):
    return get_or_create("disaster_type", "id", "disaster_name", name)


def alert(kind, text):
    return f'<div class="alert {kind}">{text}</div>'


def user_roles_from_db(user_id):
    roles = []

    for role in ROLES:
        if rows(f"SELECT user_id FROM `{role}` where user_id=%s", (user_id,)):
            roles.append(role)

    return roles


def handle_login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()

    result = rows(
        "SELECT user_id, name FROM user WHERE name=%s AND password=%s LIMIT 1",
        (username, password),
    )

    if not result:
        return alert("err", "Invalid credentials.")

    user = result[0]

    session.update(
        uid=user["user_id"],
        name=user["name"],
        roles=user_roles_from_db(user["user_id"]),
    )

    return redirect("/")


def handle_signup():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()

    role = request.form.get("role", "")

    if not username or not password or role not in ROLES:
        return alert("err", "All fields required.")

    if rows("SELECT user_id FROM user WHERE name=%s LIMIT 1", (username,)):
        return alert("err", "Username taken.")

    user_id = run(
        "INSERT INTO user (name, password) VALUES (%s, %s)", (username, password)
    )
    run(f"INSERT INTO `{role}` (user_id) VALUES (%s)", (user_id))

    return alert("ok", "Account created! You can now log in.")


def handle_post(user_id):
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()

    if not title:
        raise ValueError("Title required.")

    type_id = disaster_type_id("Community Update")
    dis_id = run(
        "INSERT INTO disaster (user_id, type_id, report_time, status, description) VALUES (%s, %s, NOW(), 'Active', %s)",
        (user_id, type_id, body),
    )

    run(
        "INSERT INTO disaster_report (disaster_id, custom_name, note) VALUES (%s, %s, %s)",
        (dis_id, title, body),
    )


def handle_disaster(user_id):
    name = request.form.get("dname", "").strip()
    dtype = request.form.get("type", "").strip()
    loc = request.form.get("loc", "").strip()
    desc = request.form.get("desc", "").strip()

    if not name or not loc or not dtype:
        raise ValueError("Name, type, and location required.")

    loc_id = location_id(loc)
    type_id = disaster_type_id(dtype)
    dis_id = run(
        "INSERT INTO disaster (user_id, type_id, report_time, status, description) VALUES (%s, %s, NOW(), 'Active', %s)",
        (user_id, type_id, desc),
    )

    run(
        "INSERT INTO disaster_report (disaster_id, custom_name, location_id, note) VALUES (%s, %s, %s, %s)",
        (dis_id, name, loc_id, desc),
    )


def handle_victim(_):
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    loc = request.form.get("loc", "").strip()
    team = request.form.get("team", "").strip() or None

    if not name or not loc:
        raise ValueError("Name and location required.")

    run(
        "INSERT INTO victim (name, phone, location_id, team_name) VALUES (%s, %s, %s, %s)",
        (name, phone, location_id(loc), team),
    )


def handle_missing(_):
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    last_seen = request.form.get("last_seen", "").strip()
    dis_id = request.form.get("dis_id", "").strip() or None
    team = request.form.get("team", "").strip() or None

    if not name or not last_seen:
        raise ValueError("Name and last seen required.")

    run(
        "INSERT INTO missingperson (name, phone, status, last_seen, disaster_id, team_name) VALUES (%s, %s, 'Missing', %s, %s, %s)",
        (name, phone, last_seen, dis_id, team),
    )


def handle_rescuer(user_id):
    team = request.form.get("team", "").strip()
    phone = request.form.get("phone", "").strip()
    loc = request.form.get("loc", "").strip()

    if not team or not loc:
        raise ValueError("Team name and location required.")

    run(
        "INSERT INTO rescueteam (team_name, phone, location_id) VALUES (%s, %s, %s)",
        (team, phone, location_id(loc)),
    )

    run("UPDATE rescuer SET team_name=%s WHERE user_id=%s", (team, user_id))


def handle_shelter(_):
    name = request.form.get("name", "").strip()
    capacity = int(request.form.get("cap", 0) or 0)
    phone = request.form.get("phone", "").strip()
    loc = request.form.get("loc", "").strip()

    if not name or capacity <= 0 or not loc:
        raise ValueError("Name, capacity, and location required.")

    run(
        "INSERT INTO shelter (shelter_name, capacity, location_id) VALUES (%s, %s, %s)",
        (name, capacity, location_id(loc)),
    )

    if phone:
        run(
            "INSERT IGNORE INTO shelter_phn (shelter_name, phone) VALUES (%s, %s)",
            (name, phone),
        )


def handle_medical(user_id):
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    loc = request.form.get("loc", "").strip()

    is_24h = 0
    if "sup" in request.form:
        is_24h = 1

    if not name or not loc:
        raise ValueError("Name and location required.")

    run(
        "INSERT INTO medicalfacility (medical_name, support_24_7, location_id, user_id) VALUES (%s, %s, %s, %s)",
        (name, is_24h, location_id(loc), user_id),
    )

    if phone:
        run(
            "INSERT IGNORE INTO medical_phn (medical_name, phone) VALUES (%s, %s)",
            (name, phone),
        )


def handle_volunteer(user_id):
    team = request.form.get("team", "").strip()

    if not team:
        raise ValueError("Please select a team.")

    if rows("SELECT 1 FROM rescuer WHERE user_id=%s", (user_id,)):
        run("UPDATE rescuer SET team_name=%s WHERE user_id=%s", (team, user_id))

    else:
        run("INSERT INTO rescuer (user_id, team_name) VALUES (%s, %s)", (user_id, team))


FORM_HANDLERS = {
    "post": (handle_post, "✅ Update posted."),
    "disaster": (handle_disaster, "✅ Disaster reported."),
    "victim": (handle_victim, "✅ Victim registered."),
    "missing": (handle_missing, "✅ Missing person reported."),
    "rescuer": (handle_rescuer, "✅ Rescue team registered."),
    "shelter": (handle_shelter, "✅ Shelter registered."),
    "medical": (handle_medical, "✅ Medical facility added."),
    "volunteer": (handle_volunteer, "✅ Volunteered for team!"),
}


def build_feed(disasters, missing_persons, victims):
    feed = []

    for disaster in disasters:
        if disaster["disaster_name"] == "Community Update":
            body = f"👤 {esc(disaster['reporter'])}"

            if disaster["description"]:
                body += f"\n{esc(disaster['description'])}"

            feed.append(
                dict(
                    type="post",
                    color="#4a9eff",
                    label=FEED_LABELS["post"],
                    title=esc(disaster["custom_name"]),
                    body=body,
                )
            )

        else:
            body = (
                f"👤 {esc(disaster['reporter'])}\n"
                f"📍 {esc(disaster['place_name'] or 'Unknown')}\n"
                f"🔴 {esc(disaster['status'])} · {esc(disaster['disaster_name'])}\n"
                f"📝 {esc(disaster['description'])}"
            )

            feed.append(
                dict(
                    type="disaster",
                    color="#ff3d2e",
                    label=FEED_LABELS["disaster"],
                    title=esc(disaster["custom_name"]),
                    body=body,
                )
            )

    for p in missing_persons:
        body = f"📍 Last seen: {esc(p['last_seen'])}"

        if p.get("dis_name"):
            body += f"\n⚠️ Linked: {esc(p['dis_name'])} @ {esc(p['dis_loc'] or '')}"

        if p.get("team_name"):
            body += f"\n🚁 Team: {esc(p['team_name'])}"

        feed.append(
            dict(
                type="missing",
                color="#ffaa00",
                label=FEED_LABELS["missing"],
                title=esc(p["name"]),
                body=body,
            )
        )

    for victim in victims:
        body = f"📍 {esc(victim['place_name'] or 'Unknown')}"

        if victim.get("phone"):
            body += f"\n📞 {esc(victim['phone'])}"

        if victim.get("team_name"):
            body += f"\n🚁 {esc(victim['team_name'])}"

        feed.append(
            dict(
                type="victim",
                color="#9b59b6",
                label=FEED_LABELS["victim"],
                title=esc(victim["name"]),
                body=body,
            )
        )

    return feed


@app.route("/", methods=["GET", "POST"])
def index():
    message = ""

    if request.args.get("logout"):
        session.clear()
        return redirect("/")

    if "uid" not in session:
        if request.method == "POST":
            if "login" in request.form:
                result = handle_login()

                if isinstance(result, str):
                    message = result

                else:
                    return result

            elif "signup" in request.form:
                message = handle_signup()

        return render_template("auth.html", message=message)

    user_id = session["uid"]
    user_roles = session.get("roles", [])

    if request.method == "POST" and "addrole" in request.form:
        new_role = request.form.get("newrole", "")

        if new_role in ROLES and new_role not in user_roles:
            run(f"INSERT IGNORE INTO `{new_role}` (user_id) VALUES (%s)", (user_id))
            session["roles"] = user_roles + [new_role]

        return redirect("/")

    can = {
        "post": "normal_user" in user_roles,
        "disaster": "normal_user" in user_roles,
        "victim": "normal_user" in user_roles,
        "missing": "normal_user" in user_roles,
        "rescuer": "rescuer" in user_roles,
        "shelter": "shelteradmin" in user_roles,
        "medical": "medicaladmin" in user_roles,
        "volunteer": "normal_user" in user_roles,
    }

    if request.method == "POST" and "f" in request.form:
        form_type = request.form.get("f")
        handler, success_msg = FORM_HANDLERS.get(form_type, (None, None))

        if not handler or not can.get(form_type):
            message = alert("err", "Access denied.")

        else:
            try:
                handler(user_id)
                message = alert("ok", success_msg)

            except (ValueError, Exception) as ex:
                message = alert("err", f"❌ {esc(str(ex))}")

    disasters = rows(
        """SELECT dr.custom_name, d.disaster_id, d.description, dr.report_time,
                  d.status, dt.disaster_name, l.place_name, u.name AS reporter
           FROM disaster_report dr
           JOIN disaster d      ON dr.disaster_id = d.disaster_id
           LEFT JOIN location l ON dr.location_id = l.location_id
           LEFT JOIN disaster_type dt ON d.type_id = dt.id
           LEFT JOIN user u     ON d.user_id = u.user_id
           ORDER BY dr.report_time DESC"""
    )

    missing_persons = rows(
        """SELECT mp.*, dr.custom_name AS dis_name, l2.place_name AS dis_loc
           FROM missingperson mp
           LEFT JOIN disaster d        ON mp.disaster_id = d.disaster_id
           LEFT JOIN disaster_report dr ON d.disaster_id = dr.disaster_id
           LEFT JOIN location l2        ON dr.location_id = l2.location_id
           ORDER BY mp.missing_id DESC"""
    )

    victims = rows("""SELECT v.*, l.place_name
           FROM victim v
           LEFT JOIN location l ON v.location_id = l.location_id
           ORDER BY v.victim_id DESC""")

    rescue_teams = rows("""SELECT rt.*, l.place_name
           FROM rescueteam rt
           LEFT JOIN location l ON rt.location_id = l.location_id""")

    shelters = rows(
        """SELECT s.*, l.place_name, GROUP_CONCAT(sp.phone SEPARATOR ', ') AS phones
           FROM shelter s
           LEFT JOIN location l    ON s.location_id = l.location_id
           LEFT JOIN shelter_phn sp ON s.shelter_name = sp.shelter_name
           GROUP BY s.shelter_name"""
    )

    medicals = rows(
        """SELECT mf.*, l.place_name, GROUP_CONCAT(mp.phone SEPARATOR ', ') AS phones
           FROM medicalfacility mf
           LEFT JOIN location l    ON mf.location_id = l.location_id
           LEFT JOIN medical_phn mp ON mf.medical_name = mp.medical_name
           GROUP BY mf.medical_name"""
    )

    for team in rescue_teams:
        result = rows(
            "SELECT COUNT(*) AS c FROM rescuer r JOIN normal_user nu ON r.user_id=nu.user_id WHERE r.team_name=%s",
            (team["team_name"],),
        )

        team["volunteer_count"] = 0
        if result:
            team["volunteer_count"] = result[0]["c"]

    vol_row = rows("SELECT team_name FROM rescuer WHERE user_id=%s LIMIT 1", (user_id,))

    return render_template(
        "dashboard.html",
        message=message,
        username=session.get("name", ""),
        display_role=", ".join(ROLES.get(r, r) for r in user_roles) or "User",
        user_roles=user_roles,
        roles_map=ROLES,
        available_roles=[r for r in ROLES if r not in user_roles],
        can=can,
        disasters=disasters,
        missing_persons=missing_persons,
        victims=victims,
        rescue_teams=rescue_teams,
        shelters=shelters,
        medicals=medicals,
        feed_items=build_feed(disasters, missing_persons, victims),
        volunteer_team=vol_row[0]["team_name"] if vol_row else None,
    )


if __name__ == "__main__":
    app.run(debug=True)
