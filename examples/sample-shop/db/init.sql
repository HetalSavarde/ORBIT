CREATE TABLE orders (
  id SERIAL PRIMARY KEY,
  item TEXT NOT NULL,
  qty INT NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE products (
  id SERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  price_cents INT NOT NULL
);
INSERT INTO products (name, price_cents) VALUES
  ('widget', 999), ('gadget', 2499), ('gizmo', 1450);
INSERT INTO orders (item, qty) VALUES ('widget', 1);