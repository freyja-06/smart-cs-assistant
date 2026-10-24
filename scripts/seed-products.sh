#!/bin/bash

echo "🌱 Seeding sample products..."
echo ""

API_URL="http://localhost:3000/api/v1"

# Sample products
products='[
  {
    "modelCode": "LG-WM-2024-INV",
    "name": "LG Smart Inverter Washing Machine 9kg",
    "category": "washing_machine",
    "description": "AI Direct Drive technology, TurboWash, Steam cleaning",
    "manufacturer": "LG"
  },
  {
    "modelCode": "SAMSUNG-AC-AR12",
    "name": "Samsung Wind-Free Air Conditioner 12000 BTU",
    "category": "air_conditioner",
    "description": "Digital Inverter, Wind-Free cooling, SmartThings compatible",
    "manufacturer": "Samsung"
  },
  {
    "modelCode": "PANASONIC-RF-550",
    "name": "Panasonic Multi-door Refrigerator 550L",
    "category": "refrigerator",
    "description": "Inverter compressor, Prime Fresh+, Ag Clean filter",
    "manufacturer": "Panasonic"
  }
]'

# Create each product
echo "$products" | jq -c '.[]' | while read -r product; do
    modelCode=$(echo "$product" | jq -r '.modelCode')
    echo "Creating product: $modelCode"
    
    curl -s -X POST "$API_URL/products" \
      -H "Content-Type: application/json" \
      -d "$product" | jq '.'
    
    echo ""
done

echo "✅ Seeding complete!"
echo ""
echo "View products at: http://localhost:5173"
