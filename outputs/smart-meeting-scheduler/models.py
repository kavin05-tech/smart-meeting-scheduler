from datetime import date, datetime, time, timedelta

from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


meeting_participants = db.Table(
    "meeting_participants",
    db.Column("meeting_id", db.Integer, db.ForeignKey("meeting.id"), primary_key=True),
    db.Column("employee_id", db.Integer, db.ForeignKey("employee.id"), primary_key=True),
)


class Employee(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    employee_id = db.Column(db.String(40), unique=True, nullable=False, index=True)
    department = db.Column(db.String(80), nullable=False)
    busy_intervals = db.relationship("BusyInterval", backref="employee", cascade="all, delete-orphan")
    meetings = db.relationship("Meeting", secondary=meeting_participants, back_populates="employees")


class BusyInterval(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employee.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    description = db.Column(db.String(180), nullable=False)


class Meeting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)
    priority = db.Column(db.String(30), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Scheduled")
    conflicts_resolved = db.Column(db.Integer, default=0)
    employees = db.relationship("Employee", secondary=meeting_participants, back_populates="meetings")


class ConflictLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    meeting_title = db.Column(db.String(160), nullable=False)
    employee_name = db.Column(db.String(120), nullable=False)
    conflict_time = db.Column(db.String(80), nullable=False)
    reason = db.Column(db.String(180), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def dt_for(day, clock):
    return datetime.combine(day, clock)


def minutes_between(start, end):
    return int((dt_for(date.today(), end) - dt_for(date.today(), start)).total_seconds() // 60)


def overlaps(start_a, end_a, start_b, end_b):
    return start_a < end_b and start_b < end_a


def seed_sample_data():
    if Employee.query.first():
        return

    employees = [
        Employee(name="Ava Thompson", employee_id="EMP-1001", department="Engineering"),
        Employee(name="Noah Patel", employee_id="EMP-1002", department="Product"),
        Employee(name="Mia Rodriguez", employee_id="EMP-1003", department="Sales"),
        Employee(name="Liam Chen", employee_id="EMP-1004", department="Operations"),
        Employee(name="Sophia Williams", employee_id="EMP-1005", department="Finance"),
        Employee(name="Ethan Brown", employee_id="EMP-1006", department="Marketing"),
    ]
    db.session.add_all(employees)
    db.session.flush()

    today = date.today()
    intervals = [
        (employees[0], today, time(9, 0), time(10, 30), "Sprint planning"),
        (employees[0], today, time(13, 0), time(14, 0), "Code review"),
        (employees[1], today, time(10, 0), time(11, 0), "Roadmap review"),
        (employees[2], today, time(11, 30), time(12, 30), "Customer call"),
        (employees[3], today, time(15, 0), time(16, 0), "Vendor sync"),
        (employees[4], today + timedelta(days=1), time(9, 30), time(10, 30), "Budget close"),
        (employees[5], today + timedelta(days=1), time(14, 0), time(15, 30), "Campaign review"),
    ]
    db.session.add_all(
        BusyInterval(employee=e, date=d, start_time=s, end_time=en, description=desc)
        for e, d, s, en, desc in intervals
    )

    meeting = Meeting(
        title="Executive Weekly Sync",
        date=today,
        start_time=time(16, 0),
        end_time=time(17, 0),
        duration_minutes=60,
        priority="High",
        conflicts_resolved=2,
    )
    meeting.employees = employees[:4]
    db.session.add(meeting)
    db.session.commit()
