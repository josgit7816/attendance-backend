from . import db
from datetime import datetime, timezone, timedelta
import bcrypt
panama_tz = timezone(timedelta(hours=-5))
class User(db.Model):
    __tablename__ = 'users'
    user_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(50), nullable=False)  # 'employee', 'manager', 'admin'
    first_name = db.Column(db.String(100))
    last_name = db.Column(db.String(100))
    pin = db.Column(db.String(255))  # Hashed PIN for clock-in
    hourly_wage = db.Column(db.Float, nullable=True)  # New: Hourly wage for payroll
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    def set_password(self, password):
        self.password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    def check_password(self, password):
        return bcrypt.checkpw(password.encode('utf-8'), self.password_hash.encode('utf-8'))

    def set_pin(self, pin):
        self.pin = bcrypt.hashpw(pin.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    def check_pin(self, pin):
        return bcrypt.checkpw(pin.encode('utf-8'), self.pin.encode('utf-8'))

class Location(db.Model):
    __tablename__ = 'locations'
    location_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False)
    address = db.Column(db.String(255))
    timezone = db.Column(db.String(50), default='UTC')
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class Shift(db.Model):
    __tablename__ = 'shifts'
    shift_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    location_id = db.Column(db.Integer, db.ForeignKey('locations.location_id'))
    status = db.Column(db.String(50), default='confirmed')  # 'confirmed', 'pending', 'cancelled'
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class Attendance(db.Model):
    __tablename__ = 'attendance'
    attendance_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    shift_id = db.Column(db.Integer, db.ForeignKey('shifts.shift_id'))
    clock_in_time = db.Column(db.DateTime(timezone=True))  
    clock_out_time = db.Column(db.DateTime(timezone=True)) 
    clock_in_lat = db.Column(db.Float)  # New: Latitude for clock-in
    clock_in_lon = db.Column(db.Float)  # New: Longitude for clock-in
    clock_out_lat = db.Column(db.Float)  # New: Latitude for clock-out
    clock_out_lon = db.Column(db.Float)  # New: Longitude for clock-out
    total_hours = db.Column(db.Float, default=0.0)  # New: Auto-calculated hours worked
    break_duration = db.Column(db.Integer, default=0)  # In minutes
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
     # Relationship to Breaks
    breaks = db.relationship('Break', backref='attendance', lazy=True, cascade='all, delete-orphan')


    def calculate_total_hours(self):
        #print("clock in time: ", self.clock_in_time.tzinfo is not None and self.clock_in_time.tzinfo.utcoffset(self.clock_in_time) is not None)
        #print("clock out time: ", self.clock_out_time.tzinfo is not None and self.clock_out_time.tzinfo.utcoffset(self.clock_out_time) is not None)
        """Helper to recalculate total_hours based on clock times and breaks."""
        if not self.clock_in_time or not self.clock_out_time:
            return 0.0
        #if self.clock_in_time.tzinfo is None:
        #   self.clock_in_time = self.clock_in_time.replace(tzinfo=timezone.utc)

        # Ensure both datetimes are timezone-aware (convert to UTC if naive)
        if self.clock_in_time.tzinfo is None:
            self.clock_in_time = self.clock_in_time.replace(tzinfo=timezone.utc)
            
        if self.clock_out_time.tzinfo is None:
           self.clock_out_time = self.clock_out_time.replace(tzinfo=timezone.utc)

        total_duration = (self.clock_out_time - self.clock_in_time).total_seconds() / 3600  # Hours
        #print("TOTAL DURATION: ", total_duration)
        break_duration = sum((b.end_time - b.start_time).total_seconds() / 3600 for b in self.breaks if b.end_time)
        return max(0, total_duration - break_duration)

    def calculate_night_hours(self):
        if not self.clock_in_time or not self.clock_out_time:
            return 0.0
        
        """     if self.clock_in_time.tzinfo is None:
            self.clock_in_time = self.clock_in_time.replace(tzinfo=timezone.utc)
            
        if self.clock_out_time.tzinfo is None:
           self.clock_out_time = self.clock_out_time.replace(tzinfo=timezone.utc) """

        local_start = self.clock_in_time.astimezone(panama_tz)
        local_end = self.clock_out_time.astimezone(panama_tz)

        night_hours = 0.0
        current = local_start

        while current < local_end:
            day_night_start = current.replace(hour=18, minute=0, second=0, microsecond=0)
            next_day = current + timedelta(days=1)
            day_night_end = next_day.replace(hour=6, minute=0, second=0, microsecond=0)
            overlap_start = max(current, day_night_start)
            overlap_end = min(local_end, day_night_end)
            if overlap_start < overlap_end:
                night_hours += (overlap_end - overlap_start).total_seconds() / 3600
            current = next_day
        return night_hours

    def get_payroll_hours(self):
        if not self.clock_in_time or not self.clock_out_time:
            return 0.0
        local_start = self.clock_in_time.astimezone(panama_tz)
        local_end = self.clock_out_time.astimezone(panama_tz)
        raw_duration = (local_end - local_start).total_seconds() / 3600
        break_duration = sum((b.end_time - b.start_time).total_seconds() / 3600 for b in self.breaks if b.end_time)
        print("user_id: ", self.user_id)
        print("break duration: ", break_duration)
        night_hours = self.calculate_night_hours()
        print("night hours: ", night_hours)
        is_mixed = 0 < night_hours <= 3
        print("value is_mixed: ", is_mixed)
        if is_mixed and abs(raw_duration - 7.5) < 0.01:
            return max(0, 8.0 - break_duration)
        return max(0, raw_duration - break_duration)
class Break(db.Model):  # New model for tracking individual breaks
    __tablename__ = 'breaks'
    break_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    attendance_id = db.Column(db.Integer, db.ForeignKey('attendance.attendance_id'), nullable=False)
    start_time = db.Column(db.DateTime(timezone=True))
    end_time = db.Column(db.DateTime(timezone=True))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
class TimeOffRequest(db.Model):
    __tablename__ = 'time_off_requests'
    request_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    reason = db.Column(db.Text)
    status = db.Column(db.String(50), default='pending')  # 'pending', 'approved', 'denied'
    manager_id = db.Column(db.Integer, db.ForeignKey('users.user_id'))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))