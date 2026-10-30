@echo off
setlocal

echo 🌱 Running database seed...
cd /d "%~dp0..\backend"
npm run seed
