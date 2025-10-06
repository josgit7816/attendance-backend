from datetime import datetime, timezone, timedelta
from sqlalchemy import desc, func, text, select
from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from .models import Attendance, User, Break, Shift, db
from . import jwt  # For JWT callbacks if needed
import pytz
from .utils import format_datetime

panama_tz = timezone(timedelta(hours=-5))


api_bp = Blueprint('api', __name__)

@api_bp.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'healthy'}), 200

@api_bp.route('/auth/login', methods=['POST'])
def login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    user = User.query.filter_by(email=email).first()
    if user and user.check_password(password):
        #access_token = create_access_token(identity={'user_id': user.user_id, 'role': user.role})
        access_token = create_access_token(
            identity=str(user.user_id),
            additional_claims={"role": user.role}
            )
        return jsonify({'access_token': access_token}), 200
    return jsonify({'error': 'Invalid credentials'}), 401

@api_bp.route('/users', methods=['GET'])
@jwt_required()
def get_users():
    current_user = get_jwt_identity()
    claims = get_jwt()
    user_role = claims["role"]
    if user_role not in ['manager', 'admin']:
        return jsonify({'error': 'Unauthorized'}), 403
    
    users = User.query.all()
    return jsonify([{
        'user_id': u.user_id,
        'email': u.email,
        'role': u.role,
        'first_name': u.first_name,
        'last_name': u.last_name,
        'hourly_wage': u.hourly_wage  # New: Include hourly_wage
    } for u in users]), 200

@api_bp.route('/users/<int:user_id>', methods=['GET'])
@jwt_required()
def get_user(user_id):
    current_user = get_jwt_identity()
    claims = get_jwt()
    user_role = claims["role"]

    if user_role == claims["role"] == 'employee' and int(current_user) != user_id:
        return jsonify({'error': 'Unauthorized: Cannot access other users\' data'}), 403

    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    return jsonify({
        'user_id': user.user_id,
        'email': user.email,
        'role': user.role,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'hourly_wage': user.hourly_wage  # New: Include hourly_wage
    }), 200

@api_bp.route('/users', methods=['POST'])
@jwt_required()
def create_user():
    #current_user = get_jwt_identity()
    current_user_id = get_jwt_identity()  # string user_id
    claims = get_jwt()
    user_role = claims["role"]
    if user_role != 'admin':
        return jsonify({'error': 'Unauthorized: Admin access required'}), 403

    data = request.get_json()
    if not data:
        return jsonify({'error': 'No input data provided'}), 400

    # Required fields
    email = data.get('email')
    password = data.get('password')
    role = data.get('role')
    first_name = data.get('first_name')
    last_name = data.get('last_name')
    pin = data.get('pin')  # Optional PIN for clock-in
    hourly_wage = data.get('hourly_wage')  # New: Optional hourly_wage

    # Validation
    if not all([email, password, role]):
        return jsonify({'error': 'Missing required fields: email, password, role'}), 400
    if role not in ['employee', 'manager', 'admin']:
        return jsonify({'error': 'Invalid role. Must be employee, manager, or admin'}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Email already exists'}), 409

    # Create new user
    try:
        user = User(
            email=email,
            role=role,
            first_name=first_name,
            last_name=last_name,
            hourly_wage=hourly_wage
        )
        user.set_password(password)
        if pin:
            user.set_pin(pin)
        
        db.session.add(user)
        db.session.commit()

        return jsonify({
            'status': 'success',
            'user': {
                'user_id': user.user_id,
                'email': user.email,
                'role': user.role,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'hourly_wage': user.hourly_wage

            }
        }), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'Failed to create user: {str(e)}'}), 500


@api_bp.route('/attendance/clock-in', methods=['POST'])
@jwt_required()
def clock_in():
    current_user = get_jwt_identity()
    data = request.get_json()

    print("data info: ", data)
    print("user id: ", current_user)

    # Optional PIN verification for extra security (e.g., for shared devices)
    pin = data.get('pin')
    user = User.query.get(current_user)
    if pin and not user.check_pin(pin):
        return jsonify({'error': 'Invalid PIN'}), 401

    # Create new attendance record
    shift_id = data.get('shift_id')  # Optional
    geolocation = data.get('geolocation', {})  # { 'lat': float, 'lon': float }
    
    attendance = Attendance(
        user_id=current_user,
        #shift_id=shift_id,
        clock_in_time=datetime.now(timezone.utc),
        clock_in_lat=geolocation.get('lat'),
        clock_in_lon=geolocation.get('lon'),
        notes=data.get('notes')
    )
    db.session.add(attendance)
    db.session.commit()

    return jsonify({
        'status': 'success',
        'attendance_id': attendance.attendance_id,
        'clock_in_time': attendance.clock_in_time.isoformat()
    }), 201

@api_bp.route('/attendance/clock-out', methods=['POST'])
@jwt_required()
def clock_out():
    current_user = get_jwt_identity()
    data = request.get_json()

    # Optional PIN verification
    pin = data.get('pin')
    user = User.query.get(current_user)
    #user = User.query.get(current_user['user_id'])
    if pin and not user.check_pin(pin):
        return jsonify({'error': 'Invalid PIN'}), 401

    # Find the most recent open attendance (no clock_out_time)
    attendance = Attendance.query.filter_by(
        user_id=int(current_user),
        clock_out_time=None
    ).order_by(desc(Attendance.clock_in_time)).first()

    if not attendance:
        return jsonify({'error': 'No open attendance record found'}), 404

    geolocation = data.get('geolocation', {})
    attendance.clock_out_time = datetime.now(timezone.utc)
    attendance.clock_out_lat = geolocation.get('lat')
    attendance.clock_out_lon = geolocation.get('lon')
    attendance.break_duration = data.get('break_duration', attendance.break_duration)
    attendance.notes = data.get('notes', attendance.notes)
      # New: Auto-calculate total_hours
    attendance.total_hours = attendance.calculate_total_hours()
    db.session.commit()

    return jsonify({
        'status': 'success',
        'attendance_id': attendance.attendance_id,
        'clock_out_time': attendance.clock_out_time.isoformat(),
        'total_hours': attendance.total_hours
    }), 200


# New: Endpoint to start a break (only if clocked in and no open break)
@api_bp.route('/attendance/break-start', methods=['POST'])
@jwt_required()
def break_start():
    current_user = get_jwt_identity()
    data = request.get_json()

    pin = data.get('pin')
    user = User.query.get(current_user)
    if pin and not user.check_pin(pin):
        return jsonify({'error': 'Invalid PIN'}), 401

    # Find open attendance
    attendance = Attendance.query.filter_by(
        user_id=current_user,
        clock_out_time=None
    ).order_by(desc(Attendance.clock_in_time)).first()

    if not attendance:
        return jsonify({'error': 'No open attendance record found. Clock in first.'}), 404

    # Check for existing open break
    open_break = Break.query.filter_by(
        attendance_id=attendance.attendance_id,
        end_time=None
    ).first()

    if open_break:
        return jsonify({'error': 'Already on a break. End the current break first.'}), 400

    break_record = Break(
        attendance_id=attendance.attendance_id,
        start_time=datetime.now(timezone.utc),
        notes=data.get('notes')
    )
    db.session.add(break_record)
    db.session.commit()

    return jsonify({
        'status': 'success',
        'break_id': break_record.break_id,
        'start_time': break_record.start_time.isoformat()
    }), 201

# New: Endpoint to end a break (only if on an open break)
@api_bp.route('/attendance/break-end', methods=['POST'])
@jwt_required()
def break_end():
    current_user = get_jwt_identity()
    data = request.get_json()

    pin = data.get('pin')
    user = User.query.get(current_user)
    if pin and not user.check_pin(pin):
        return jsonify({'error': 'Invalid PIN'}), 401

    # Find open attendance
    attendance = Attendance.query.filter_by(
        user_id=current_user,
        clock_out_time=None
    ).order_by(desc(Attendance.clock_in_time)).first()

    if not attendance:
        return jsonify({'error': 'No open attendance record found.'}), 404

    # Find open break
    open_break = Break.query.filter_by(
        attendance_id=attendance.attendance_id,
        end_time=None
    ).order_by(desc(Break.start_time)).first()

    if not open_break:
        return jsonify({'error': 'No active break found.'}), 404

    open_break.end_time = datetime.now(timezone.utc)
    open_break.notes = data.get('notes', open_break.notes)
    open_break.updated_at = datetime.now(timezone.utc)

    # Recalculate total_hours if clocked out already (for edits), but since clock-out is after, it's optional here
    if attendance.clock_out_time:
        attendance.total_hours = attendance.calculate_total_hours()

    db.session.commit()

    return jsonify({
        'status': 'success',
        'break_id': open_break.break_id,
        'end_time': open_break.end_time.isoformat(),
        'break_duration_minutes': (open_break.end_time - open_break.start_time).total_seconds() / 60
    }), 200
@api_bp.route('/attendance', methods=['GET'])
@jwt_required()
def get_attendance():
    current_user_id = get_jwt_identity()
    user_id = request.args.get('user_id', type=int)
    start_date = request.args.get('start_date')  # ISO format, e.g., '2025-09-01'
    end_date = request.args.get('end_date')      # ISO format
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)

    claims = get_jwt()
    user_role = claims["role"]
    #print("user role: ", user_role)
    #print("user id: ", user_id)
    #print("current user id:", current_user_id)

    # Permission check: Employees can only view their own; managers/admins can view others
    if user_role == 'employee' and user_id and user_id != int(current_user_id):
        print("entro a validacion")
        return jsonify({'error': 'Unauthorized'}), 403
    if not user_id:
        user_id = current_user_id if user_role == 'employee' else None

    print("final value of user_id: ", user_id)

    query = Attendance.query
    if user_id:
        query = query.filter_by(user_id=user_id)
    if start_date:
        query = query.filter(Attendance.clock_in_time >= datetime.fromisoformat(start_date))
    if end_date:
        query = query.filter(Attendance.clock_in_time <= datetime.fromisoformat(end_date))

    attendance_records = query.order_by(desc(Attendance.clock_in_time)).paginate(page=page, per_page=per_page, error_out=False)

    target_timezone = pytz.timezone('America/Panama')  # Change to your timezone
    
    def convert_to_local(dt):
        if dt is None:
            return None
        # Assuming dt is stored as UTC in database
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(target_timezone)

    return jsonify({
        'records': [{
            'attendance_id': a.attendance_id,
            'user_id': a.user_id,
            'shift_id': a.shift_id,
             'clock_in_time': format_datetime(convert_to_local(a.clock_in_time)) if a.clock_in_time else None,
            #'clock_in_time': a.clock_in_time.isoformat() if a.clock_in_time else None,
            'clock_out_time': format_datetime(convert_to_local(a.clock_out_time)) if a.clock_out_time else None,
            'total_hours': a.total_hours,  # New: Include calculated hours
            'total_break_duration_minutes': sum((b.end_time - b.start_time).total_seconds() / 60 for b in a.breaks if b.end_time),  # New: Sum of break durations
            #'clock_in_time': a.clock_in_time.astimezone(panama_tz).isoformat() if a.clock_in_time else None,
            #'clock_out_time': a.clock_out_time.astimezone(panama_tz).isoformat() if a.clock_out_time else None,
            'break_duration': a.break_duration,
            'notes': a.notes,
            'geolocation_in': {'lat': a.clock_in_lat, 'lon': a.clock_in_lon},
            'geolocation_out': {'lat': a.clock_out_lat, 'lon': a.clock_out_lon},
            'breaks': [{  # New: Include break details
                'break_id': b.break_id,
                'start_time': format_datetime(convert_to_local(b.start_time)) if b.start_time else None,
                'end_time': format_datetime(convert_to_local(b.end_time)) if b.end_time else None,
                'notes': b.notes
            } for b in a.breaks]
        } for a in attendance_records.items],
        'total': attendance_records.total,
        'pages': attendance_records.pages,
        'current_page': attendance_records.page
    }), 200

@api_bp.route('/attendance/overview', methods=['GET'])
@jwt_required()
def get_attendance_overview():
    #print("entrando a overview")
    current_user = get_jwt_identity()

    claims = get_jwt()
    user_role = claims["role"]
    #print("antes de validacion")
    if user_role not in ['manager', 'admin']:
        return jsonify({'error': 'Unauthorized: Manager or Admin access required'}), 403
    #print("antes de leer parametros")
    # Query parameters
    user_id = request.args.get('user_id', type=int)
    location_id = request.args.get('location_id', type=int)
    start_date = request.args.get('start_date')  # ISO format, e.g., '2025-09-01'
    end_date = request.args.get('end_date')      # ISO format

    try:
        # Base queries for attendance
        attendance_query = Attendance.query
        shift_query = Shift.query

        # Apply filters
        if user_id:
            attendance_query = attendance_query.filter_by(user_id=user_id)
            shift_query = shift_query.filter_by(user_id=user_id)
        if location_id:
            attendance_query = attendance_query.join(Shift).filter(Shift.location_id == location_id)
            shift_query = shift_query.filter_by(location_id=location_id)
        if start_date:
            start_dt = datetime.fromisoformat(start_date)
            attendance_query = attendance_query.filter(Attendance.clock_in_time >= start_dt)
            shift_query = shift_query.filter(Shift.start_time >= start_dt)
        if end_date:
            end_dt = datetime.fromisoformat(end_date)
            attendance_query = attendance_query.filter(Attendance.clock_in_time <= end_dt)
            shift_query = shift_query.filter(Shift.start_time <= end_dt)

        # Aggregate attendance metrics
        total_hours_result = attendance_query.with_entities(
            func.sum(Attendance.total_hours).label('total_hours')
        ).scalar() or 0.0

        total_shifts_completed = attendance_query.count()

        total_break_duration = attendance_query.join(Break).filter(
            Break.end_time.isnot(None)
        ).with_entities(
            func.sum(func.timestampdiff(text('SECOND'), Break.start_time, Break.end_time) / 60).label('total_break_minutes')
        ).scalar() or 0.0

        # Count scheduled shifts
        total_shifts_scheduled = shift_query.filter_by(status='confirmed').count()

        # Calculate absences: Shifts with no matching attendance
        #attended_shift_ids = attendance_query.with_entities(Attendance.shift_id).distinct().subquery()
        attended_shift_ids = (
             select(Attendance.shift_id)
            .distinct()
            .select_from(Attendance)
        )


        #absences = shift_query.filter_by(status='confirmed').filter(
        #    Shift.shift_id.notin_(attended_shift_ids)
        #).count()

        absences = (
            shift_query.filter_by(status='confirmed')
            .filter(Shift.shift_id.notin_(attended_shift_ids))
            .count()
            )

        # Group by employee for per-user breakdown
        per_employee = attendance_query.join(User).group_by(User.user_id).with_entities(
            User.user_id,
            User.first_name,
            User.last_name,
            func.sum(Attendance.total_hours).label('total_hours'),
            func.count(Attendance.attendance_id).label('shifts_completed')
        ).all()

        return jsonify({
            'status': 'success',
            'overview': {
                'total_hours': float(total_hours_result),
                'total_shifts_completed': total_shifts_completed,
                'total_shifts_scheduled': total_shifts_scheduled,
                'total_absences': absences,
                'total_break_duration_minutes': float(total_break_duration),
                'per_employee': [{
                    'user_id': emp.user_id,
                    'name': f"{emp.first_name} {emp.last_name}".strip(),
                    'total_hours': float(emp.total_hours or 0.0),
                    'shifts_completed': emp.shifts_completed
                } for emp in per_employee]
            }
        }), 200
    except Exception as e:
        return jsonify({'error': f'Failed to generate overview: {str(e)}'}), 500
    
@api_bp.route('/payroll/report', methods=['GET'])
@jwt_required()
def get_payroll_report():
    current_user = get_jwt_identity()

    claims = get_jwt()
    user_role = claims["role"]

    if user_role not in ['manager', 'admin']:
        return jsonify({'error': 'Unauthorized: Manager or Admin access required'}), 403

    user_id = request.args.get('user_id', type=int)
    location_id = request.args.get('location_id', type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    try:
        # --- Step 1: Build base Attendance query ---
        attendance_query = db.session.query(Attendance).join(User)
        if user_id:
            attendance_query = attendance_query.filter(Attendance.user_id == user_id)
        if location_id:
            attendance_query = attendance_query.join(Shift).filter(Shift.location_id == location_id)
        if start_date:
            start_dt = datetime.fromisoformat(start_date)
            attendance_query = attendance_query.filter(Attendance.clock_in_time >= start_dt)
        if end_date:
            end_dt = datetime.fromisoformat(end_date)
            attendance_query = attendance_query.filter(Attendance.clock_in_time <= end_dt)

        attendances = attendance_query.all()

        grouped = {}
        for a in attendances:
            if a.user_id not in grouped:
                grouped[a.user_id] = []
            grouped[a.user_id].append(a)

     

        per_employee = []
        total_gross = 0.0
        total_social_security = 0.0
        total_educational_insurance = 0.0
        total_deductions = 0.0
        total_net = 0.0

        
        for u_id, atts in grouped.items():
            user = User.query.get(u_id)
            total_hours = sum(a.calculate_total_hours() for a in atts)
            #print("TOTAL houres:",  total_hours)
            total_payroll_hours = sum(a.get_payroll_hours() for a in atts)
            print("total_payroll_hours: ", total_payroll_hours)
            shifts_completed = len(atts)
            total_break_minutes = sum((b.end_time - b.start_time).total_seconds() / 60 for a in atts for b in a.breaks if b.end_time)

            gross = total_payroll_hours * (user.hourly_wage or 0.0)
            social_security = gross * 0.0975
            educational_insurance = gross * 0.0125
            deductions = social_security + educational_insurance
            net = gross - deductions

            total_gross += gross
            total_social_security += social_security
            total_educational_insurance += educational_insurance
            total_deductions += deductions
            total_net += net

            per_employee.append({
                 'user_id': u_id,
                'name': f"{user.first_name} {user.last_name}".strip(),
                'hourly_wage': float(user.hourly_wage) if user.hourly_wage else None,
                'total_hours': float(total_hours),
                'shifts_completed': shifts_completed,
                'total_break_minutes': float(total_break_minutes),
                'gross_salary': float(gross),
                'social_security': float(social_security),
                'educational_insurance': float(educational_insurance),
                'total_deductions': float(deductions),
                'net_salary': float(net)
            })

        #total_cost = sum((emp.total_hours or 0) * (emp.hourly_wage or 0) for emp in payroll_data if emp.hourly_wage)

        return jsonify({
            'status': 'success',
            'report': {
                'total_gross': float(total_gross),
                'total_social_security': float(total_social_security),
                'total_educational_insurance': float(total_educational_insurance),
                'total_deductions': float(total_deductions),
                'total_net': float(total_net),
                'per_employee': per_employee
            }
        }), 200
    except Exception as e:
        return jsonify({'error': f'Failed to generate payroll report: {str(e)}'}), 500