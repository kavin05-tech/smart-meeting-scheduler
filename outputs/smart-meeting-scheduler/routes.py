import csv
from bisect import bisect_left
from datetime import date, datetime, time, timedelta
from io import BytesIO, StringIO

from flask import Blueprint, Response, flash, jsonify, redirect, render_template, request, send_file, url_for
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from models import BusyInterval, ConflictLog, Employee, Meeting, db, dt_for, minutes_between, overlaps


bp = Blueprint("main", __name__)
WORK_START = time(8, 0)
WORK_END = time(18, 0)


def parse_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_time(value):
    return datetime.strptime(value, "%H:%M").time()


def fmt(clock):
    return clock.strftime("%I:%M %p").lstrip("0")


def get_employee_busy_blocks(employee_ids, day):
    blocks = []
    intervals = BusyInterval.query.filter(
        BusyInterval.employee_id.in_(employee_ids),
        BusyInterval.date == day,
    ).all()
    for interval in intervals:
        blocks.append((dt_for(day, interval.start_time), dt_for(day, interval.end_time), interval.description))

    meetings = Meeting.query.join(Meeting.employees).filter(
        Employee.id.in_(employee_ids),
        Meeting.date == day,
    ).all()
    for meeting in meetings:
        blocks.append((dt_for(day, meeting.start_time), dt_for(day, meeting.end_time), f"Meeting: {meeting.title}"))
    return blocks


def merge_intervals(blocks):
    if not blocks:
        return []
    ordered = sorted(blocks, key=lambda item: item[0])
    merged = [[ordered[0][0], ordered[0][1], [ordered[0][2]]]]
    for start, end, reason in ordered[1:]:
        last = merged[-1]
        if start <= last[1]:
            last[1] = max(last[1], end)
            last[2].append(reason)
        else:
            merged.append([start, end, [reason]])
    return merged


def find_best_slot(employee_ids, day, duration_minutes):
    duration = timedelta(minutes=duration_minutes)
    day_start = dt_for(day, WORK_START)
    day_end = dt_for(day, WORK_END)
    merged = merge_intervals(get_employee_busy_blocks(employee_ids, day))
    cursor = day_start

    for start, end, _ in merged:
        if start > cursor and start - cursor >= duration:
            return cursor, cursor + duration, merged
        cursor = max(cursor, end)

    if day_end - cursor >= duration:
        return cursor, cursor + duration, merged
    return None, None, merged


def employee_day_conflicts(employee, day, start_clock, end_clock):
    found = []
    for interval in employee.busy_intervals:
        if interval.date == day and overlaps(start_clock, end_clock, interval.start_time, interval.end_time):
            found.append((f"{fmt(interval.start_time)} - {fmt(interval.end_time)}", interval.description))
    for meeting in employee.meetings:
        if meeting.date == day and overlaps(start_clock, end_clock, meeting.start_time, meeting.end_time):
            found.append((f"{fmt(meeting.start_time)} - {fmt(meeting.end_time)}", f"Meeting: {meeting.title}"))
    return found


def utilization_for(employee):
    total_minutes = 10 * 60 * 5
    busy = sum(minutes_between(i.start_time, i.end_time) for i in employee.busy_intervals)
    busy += sum(m.duration_minutes for m in employee.meetings)
    return min(100, round((busy / total_minutes) * 100, 1)) if total_minutes else 0


def longest_free_slot(employee):
    by_date = {}
    for interval in employee.busy_intervals:
        by_date.setdefault(interval.date, []).append((dt_for(interval.date, interval.start_time), dt_for(interval.date, interval.end_time), interval.description))
    for meeting in employee.meetings:
        by_date.setdefault(meeting.date, []).append((dt_for(meeting.date, meeting.start_time), dt_for(meeting.date, meeting.end_time), meeting.title))

    best = 10 * 60
    for day, blocks in by_date.items():
        cursor = dt_for(day, WORK_START)
        day_best = 0
        for start, end, _ in merge_intervals(blocks):
            day_best = max(day_best, int((start - cursor).total_seconds() // 60))
            cursor = max(cursor, end)
        day_best = max(day_best, int((dt_for(day, WORK_END) - cursor).total_seconds() // 60))
        best = min(best, day_best) if by_date else best
    return round(best / 60, 1)


def dashboard_stats():
    employees = Employee.query.all()
    meetings = Meeting.query.all()
    today = date.today()
    avg_util = round(sum(utilization_for(e) for e in employees) / len(employees), 1) if employees else 0
    conflicts = ConflictLog.query.count()
    sorted_util = sorted(((e, utilization_for(e)) for e in employees), key=lambda item: item[1], reverse=True)
    return {
        "total_employees": len(employees),
        "total_meetings": len(meetings),
        "todays_meetings": Meeting.query.filter_by(date=today).count(),
        "avg_utilization": avg_util,
        "total_conflicts": conflicts,
        "most_booked": sorted_util[0][0].name if sorted_util else "N/A",
        "least_booked": sorted_util[-1][0].name if sorted_util else "N/A",
        "free_hours": max(0, round((len(employees) * 50) - sum((utilization_for(e) / 100) * 50 for e in employees), 1)),
        "resolved": sum(m.conflicts_resolved or 0 for m in meetings),
    }


@bp.app_template_filter("timefmt")
def timefmt(value):
    return fmt(value)


@bp.route("/")
def dashboard():
    meetings = Meeting.query.order_by(Meeting.date, Meeting.start_time).limit(8).all()
    return render_template("dashboard.html", stats=dashboard_stats(), meetings=meetings, active="dashboard")


@bp.route("/employees", methods=["GET", "POST"])
def employees():
    if request.method == "POST":
        employee_id = request.form["employee_id"].strip()
        if Employee.query.filter_by(employee_id=employee_id).first():
            flash("Employee ID already exists.", "danger")
        else:
            db.session.add(Employee(
                name=request.form["name"].strip(),
                employee_id=employee_id,
                department=request.form["department"].strip(),
            ))
            db.session.commit()
            flash("Employee added successfully.", "success")
        return redirect(url_for("main.employees"))

    q = request.args.get("q", "").strip()
    query = Employee.query
    if q:
        like = f"%{q}%"
        query = query.filter((Employee.name.ilike(like)) | (Employee.employee_id.ilike(like)) | (Employee.department.ilike(like)))
    page = request.args.get("page", 1, type=int)
    pagination = query.order_by(Employee.name).paginate(page=page, per_page=8, error_out=False)
    return render_template("employees.html", pagination=pagination, q=q, active="employees")


@bp.route("/employees/<int:employee_id>/edit", methods=["POST"])
def edit_employee(employee_id):
    employee = Employee.query.get_or_404(employee_id)
    new_code = request.form["employee_id"].strip()
    duplicate = Employee.query.filter(Employee.employee_id == new_code, Employee.id != employee.id).first()
    if duplicate:
        flash("Employee ID already exists.", "danger")
    else:
        employee.name = request.form["name"].strip()
        employee.employee_id = new_code
        employee.department = request.form["department"].strip()
        db.session.commit()
        flash("Employee updated.", "success")
    return redirect(url_for("main.employees"))


@bp.route("/employees/<int:employee_id>/delete", methods=["POST"])
def delete_employee(employee_id):
    db.session.delete(Employee.query.get_or_404(employee_id))
    db.session.commit()
    flash("Employee deleted.", "success")
    return redirect(url_for("main.employees"))


@bp.route("/calendar", methods=["GET", "POST"])
def calendar():
    if request.method == "POST":
        employee = Employee.query.get_or_404(request.form.get("employee_id", type=int))
        day = parse_date(request.form["date"])
        start = parse_time(request.form["start_time"])
        end = parse_time(request.form["end_time"])
        if start >= end:
            flash("End time must be after start time.", "danger")
        elif employee_day_conflicts(employee, day, start, end):
            flash("Busy interval overlaps an existing commitment for this employee.", "danger")
        else:
            db.session.add(BusyInterval(employee=employee, date=day, start_time=start, end_time=end, description=request.form["description"].strip()))
            db.session.commit()
            flash("Busy interval added.", "success")
        return redirect(url_for("main.calendar"))

    intervals = BusyInterval.query.order_by(BusyInterval.date, BusyInterval.start_time).all()
    return render_template("calendar.html", employees=Employee.query.order_by(Employee.name).all(), intervals=intervals, active="calendar")


@bp.route("/calendar/<int:interval_id>/delete", methods=["POST"])
def delete_interval(interval_id):
    db.session.delete(BusyInterval.query.get_or_404(interval_id))
    db.session.commit()
    flash("Busy interval removed.", "success")
    return redirect(url_for("main.calendar"))


@bp.route("/meetings", methods=["GET", "POST"])
def meetings():
    result = None
    selected_ids = []
    if request.method == "POST":
        selected_ids = [int(x) for x in request.form.getlist("employee_ids")]
        duration = request.form.get("duration", type=int)
        day = parse_date(request.form["preferred_date"])
        if not selected_ids:
            flash("Select at least one required employee.", "danger")
        elif duration <= 0 or duration > 600:
            flash("Enter a valid meeting duration.", "danger")
        else:
            start, end, merged = find_best_slot(selected_ids, day, duration)
            if start:
                meeting = Meeting(
                    title=request.form["title"].strip(),
                    date=day,
                    start_time=start.time(),
                    end_time=end.time(),
                    duration_minutes=duration,
                    priority=request.form["priority"],
                    conflicts_resolved=len(merged),
                )
                meeting.employees = Employee.query.filter(Employee.id.in_(selected_ids)).all()
                db.session.add(meeting)
                db.session.commit()
                flash(f"Meeting scheduled for {day} from {fmt(start.time())} to {fmt(end.time())}.", "success")
                result = meeting
            else:
                flash("No available meeting slot.", "danger")
    all_meetings = Meeting.query.order_by(Meeting.date.desc(), Meeting.start_time.desc()).all()
    return render_template("meetings.html", employees=Employee.query.order_by(Employee.name).all(), meetings=all_meetings, result=result, selected_ids=selected_ids, active="meetings")


@bp.route("/conflicts", methods=["GET", "POST"])
def conflicts():
    conflict_rows = []
    if request.method == "POST":
        employee_ids = [int(x) for x in request.form.getlist("employee_ids")]
        day = parse_date(request.form["date"])
        start = parse_time(request.form["start_time"])
        end = parse_time(request.form["end_time"])
        if start >= end:
            flash("End time must be after start time.", "danger")
        else:
            for employee in Employee.query.filter(Employee.id.in_(employee_ids)).all():
                for conflict_time, reason in employee_day_conflicts(employee, day, start, end):
                    row = {"employee": employee.name, "time": conflict_time, "reason": reason}
                    conflict_rows.append(row)
                    db.session.add(ConflictLog(meeting_title=request.form["title"].strip(), employee_name=employee.name, conflict_time=conflict_time, reason=reason))
            db.session.commit()
            flash("Conflicts found." if conflict_rows else "No conflicts detected.", "warning" if conflict_rows else "success")
    return render_template("conflicts.html", employees=Employee.query.order_by(Employee.name).all(), conflict_rows=conflict_rows, active="conflicts")


@bp.route("/analytics")
def analytics():
    employees = Employee.query.order_by(Employee.name).all()
    rows = []
    total_meetings = max(1, Meeting.query.count())
    conflicts = ConflictLog.query.count()
    for employee in employees:
        busy_hours = round((sum(minutes_between(i.start_time, i.end_time) for i in employee.busy_intervals) + sum(m.duration_minutes for m in employee.meetings)) / 60, 1)
        meeting_count = len(employee.meetings)
        rows.append({
            "name": employee.name,
            "utilization": utilization_for(employee),
            "meetings": meeting_count,
            "busy_hours": busy_hours,
            "longest_free": longest_free_slot(employee),
            "conflict_pct": round((conflicts / total_meetings) * 100, 1),
        })
    return render_template("analytics.html", rows=rows, stats=dashboard_stats(), active="analytics")


@bp.route("/algorithm")
def algorithm():
    return render_template("algorithm.html", active="algorithm")


@bp.route("/search")
def search():
    q = request.args.get("q", "").strip()
    employees = []
    meetings = []
    intervals = []
    if q:
        like = f"%{q}%"
        employees = Employee.query.filter((Employee.name.ilike(like)) | (Employee.employee_id.ilike(like)) | (Employee.department.ilike(like))).all()
        meetings = Meeting.query.filter(Meeting.title.ilike(like)).all()
        date_values = sorted({i.date for i in BusyInterval.query.all()} | {m.date for m in Meeting.query.all()})
        try:
            target = parse_date(q)
            idx = bisect_left(date_values, target)
            if idx < len(date_values) and date_values[idx] == target:
                intervals = BusyInterval.query.filter_by(date=target).all()
                meetings += Meeting.query.filter_by(date=target).all()
        except ValueError:
            intervals = BusyInterval.query.filter(BusyInterval.description.ilike(like)).all()
    return render_template("search.html", q=q, employees=employees, meetings=meetings, intervals=intervals, active="search")


@bp.route("/export/csv")
def export_csv():
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Title", "Date", "Start", "End", "Priority", "Employees"])
    for meeting in Meeting.query.order_by(Meeting.date, Meeting.start_time).all():
        writer.writerow([meeting.title, meeting.date, fmt(meeting.start_time), fmt(meeting.end_time), meeting.priority, ", ".join(e.name for e in meeting.employees)])
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=meeting_schedule.csv"})


@bp.route("/export/pdf")
def export_pdf():
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setTitle("Meeting Schedule")
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(54, 750, "Smart Meeting Scheduler - Meeting Schedule")
    y = 710
    pdf.setFont("Helvetica", 10)
    for meeting in Meeting.query.order_by(Meeting.date, Meeting.start_time).all():
        line = f"{meeting.date} | {fmt(meeting.start_time)}-{fmt(meeting.end_time)} | {meeting.title} | {meeting.priority}"
        pdf.drawString(54, y, line[:110])
        y -= 18
        if y < 72:
            pdf.showPage()
            pdf.setFont("Helvetica", 10)
            y = 750
    pdf.save()
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="meeting_schedule.pdf", mimetype="application/pdf")
