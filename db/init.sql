CREATE TABLE IF NOT EXISTS employees (
    employee_id varchar(8) PRIMARY KEY,
    annual_leave_total integer NOT NULL CHECK (annual_leave_total >= 0),
    annual_leave_used integer NOT NULL CHECK (annual_leave_used BETWEEN 0 AND annual_leave_total),
    sick_leave_total integer NOT NULL CHECK (sick_leave_total >= 0),
    sick_leave_used integer NOT NULL CHECK (sick_leave_used BETWEEN 0 AND sick_leave_total),
    department text NOT NULL,
    asset_status text NOT NULL
);
INSERT INTO employees VALUES
    ('E101', 24, 9, 10, 2, 'Engineering', 'Laptop issued'),
    ('E102', 24, 7, 10, 3, 'Operations', 'Laptop issued'),
    ('E103', 24, 12, 10, 1, 'People', 'Replacement requested')
ON CONFLICT (employee_id) DO NOTHING;
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id varchar(20) PRIMARY KEY,
    employee_id varchar(8) NOT NULL REFERENCES employees(employee_id),
    category text NOT NULL CHECK (category IN ('HR', 'IT')),
    description text NOT NULL,
    status text NOT NULL DEFAULT 'Open',
    created_at timestamptz NOT NULL DEFAULT now()
);
