@echo off
setlocal enabledelayedexpansion

echo 🌱 Seeding sample products...
echo.

set API_URL=http://localhost:3000/api/v1

REM Product 1
echo Creating LG Washing Machine...
curl -X POST %API_URL%/products ^
  -H "Content-Type: application/json" ^
  -d "{\"modelCode\":\"LG-WM-2024-INV\",\"name\":\"LG Smart Inverter Washing Machine 9kg\",\"category\":\"washing_machine\",\"description\":\"AI Direct Drive technology, TurboWash, Steam cleaning\",\"manufacturer\":\"LG\"}"
echo.

REM Product 2
echo Creating Samsung Air Conditioner...
curl -X POST %API_URL%/products ^
  -H "Content-Type: application/json" ^
  -d "{\"modelCode\":\"SAMSUNG-AC-AR12\",\"name\":\"Samsung Wind-Free Air Conditioner 12000 BTU\",\"category\":\"air_conditioner\",\"description\":\"Digital Inverter, Wind-Free cooling, SmartThings compatible\",\"manufacturer\":\"Samsung\"}"
echo.

REM Product 3
echo Creating Panasonic Refrigerator...
curl -X POST %API_URL%/products ^
  -H "Content-Type: application/json" ^
  -d "{\"modelCode\":\"PANASONIC-RF-550\",\"name\":\"Panasonic Multi-door Refrigerator 550L\",\"category\":\"refrigerator\",\"description\":\"Inverter compressor, Prime Fresh+, Ag Clean filter\",\"manufacturer\":\"Panasonic\"}"
echo.

echo ✅ Seeding complete!
echo.
echo View products at: http://localhost:5173
pause
