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

        # --- Step 2: Build a subquery for breaks aggregated by attendance ---
        breaks_subq = (
            db.session.query(
                Break.attendance_id,
                func.sum(
                    func.timestampdiff(text('SECOND'), Break.start_time, Break.end_time) / 60
                ).label('total_break_minutes')
            )
            .group_by(Break.attendance_id)
            .subquery()
        )

             # --- Step 3: Aggregate payroll data ---
        payroll_data = (
            db.session.query(
                User.user_id,
                User.first_name,
                User.last_name,
                User.hourly_wage,
                func.sum(Attendance.total_hours).label('total_hours'),
                func.count(Attendance.attendance_id).label('shifts_completed'),
                func.sum(func.coalesce(breaks_subq.c.total_break_minutes, 0)).label('total_break_minutes')
            )
            .join(Attendance, Attendance.user_id == User.user_id)
            .outerjoin(breaks_subq, breaks_subq.c.attendance_id == Attendance.attendance_id)
            .group_by(User.user_id)
            .all()
        )
        per_employee = []
        total_gross = 0.0
        total_social_security = 0.0
        total_educational_insurance = 0.0
        total_deductions = 0.0
        total_net = 0.0

        for emp in payroll_data:
            gross = (emp.total_hours or 0.0) * (emp.hourly_wage or 0.0)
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
                'user_id': emp.user_id,
                'name': f"{emp.first_name} {emp.last_name}".strip(),
                'hourly_wage': float(emp.hourly_wage) if emp.hourly_wage else None,
                'total_hours': float(emp.total_hours or 0.0),
                'shifts_completed': emp.shifts_completed,
                'total_break_minutes': float(emp.total_break_minutes or 0.0),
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