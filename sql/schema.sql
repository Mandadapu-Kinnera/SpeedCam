-- Create DB and tables
CREATE DATABASE IF NOT EXISTS vehicle_speed_app;
USE vehicle_speed_app;

-- Users table
CREATE TABLE users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Captures table (one row per image/frame processed)
CREATE TABLE captures (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  image_path VARCHAR(255) NOT NULL,
  result_text TEXT,
  bounding_boxes JSON,       -- [{"x":..,"y":..,"w":..,"h":..}, ...]
  speed_estimate_kmph FLOAT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
