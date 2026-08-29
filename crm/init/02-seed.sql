-- Демонстрационные данные. keycloak_username совпадает с username в realm reports-realm.

INSERT INTO clients (client_id, keycloak_username, full_name, email, country) VALUES
    ('c1000000-0000-4000-8000-000000000001', 'prothetic1', 'Иванов Иван Иванович',   'prothetic1@example.com', 'RU'),
    ('c1000000-0000-4000-8000-000000000002', 'prothetic2', 'Петрова Мария Сергеевна', 'prothetic2@example.com', 'RU'),
    ('c1000000-0000-4000-8000-000000000003', 'prothetic3', 'Сидоров Пётр Алексеевич', 'prothetic3@example.com', 'RU')
ON CONFLICT (client_id) DO NOTHING;

INSERT INTO prosthetics (prosthetic_id, client_id, model, serial_number, activated_at) VALUES
    ('a1000000-0000-4000-8000-000000000001', 'c1000000-0000-4000-8000-000000000001', 'BionicPRO Hand X1', 'BP-X1-000101', '2026-02-11'),
    ('a1000000-0000-4000-8000-000000000002', 'c1000000-0000-4000-8000-000000000001', 'BionicPRO Hand X1', 'BP-X1-000102', '2026-05-20'),
    ('a1000000-0000-4000-8000-000000000003', 'c1000000-0000-4000-8000-000000000002', 'BionicPRO Hand X2', 'BP-X2-000210', '2026-03-04'),
    ('a1000000-0000-4000-8000-000000000004', 'c1000000-0000-4000-8000-000000000003', 'BionicPRO Arm A1',  'BP-A1-000317', '2026-06-15')
ON CONFLICT (prosthetic_id) DO NOTHING;
