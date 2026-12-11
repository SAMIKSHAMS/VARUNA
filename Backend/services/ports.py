"""Indian & regional seaports served to the frontend (single source of truth)."""

PORTS = [
    # --- Indian West Coast Ports ---
    {"id": "jnpt", "name": "Jawaharlal Nehru Port (JNPT, Nhava Sheva)", "state": "Maharashtra", "region": "Indian West Coast", "lat": 18.9500, "lng": 72.9500, "depth": "15.0m"},
    {"id": "mumbai", "name": "Mumbai Port", "state": "Maharashtra", "region": "Indian West Coast", "lat": 18.9333, "lng": 72.8500, "depth": "14.5m"},
    {"id": "kandla", "name": "Deendayal Port (Kandla)", "state": "Gujarat", "region": "Indian West Coast", "lat": 23.0000, "lng": 70.2167, "depth": "14.0m"},
    {"id": "mundra", "name": "Mundra Port", "state": "Gujarat", "region": "Indian West Coast", "lat": 22.7383, "lng": 69.7042, "depth": "17.5m"},
    {"id": "hazira", "name": "Hazira Port (Surat)", "state": "Gujarat", "region": "Indian West Coast", "lat": 21.1000, "lng": 72.6333, "depth": "13.0m"},
    {"id": "mormugao", "name": "Mormugao Port", "state": "Goa", "region": "Indian West Coast", "lat": 15.4167, "lng": 73.8000, "depth": "14.4m"},
    {"id": "new_mangalore", "name": "New Mangalore Port", "state": "Karnataka", "region": "Indian West Coast", "lat": 12.9333, "lng": 74.8167, "depth": "14.0m"},
    {"id": "cochin", "name": "Cochin Port (Kochi)", "state": "Kerala", "region": "Indian West Coast", "lat": 9.9667, "lng": 76.2667, "depth": "14.5m"},
    {"id": "vizhinjam", "name": "Vizhinjam Transshipment Port", "state": "Kerala", "region": "Indian West Coast", "lat": 8.3800, "lng": 76.9800, "depth": "20.0m"},

    # --- Indian East Coast Ports ---
    {"id": "tuticorin", "name": "V.O. Chidambaranar Port (Tuticorin)", "state": "Tamil Nadu", "region": "Indian East Coast", "lat": 8.7500, "lng": 78.1833, "depth": "14.2m"},
    {"id": "chennai", "name": "Chennai Port", "state": "Tamil Nadu", "region": "Indian East Coast", "lat": 13.0833, "lng": 80.3000, "depth": "16.5m"},
    {"id": "kamarajar", "name": "Kamarajar Port (Ennore)", "state": "Tamil Nadu", "region": "Indian East Coast", "lat": 13.2667, "lng": 80.3333, "depth": "16.0m"},
    {"id": "krishnapatnam", "name": "Krishnapatnam Port", "state": "Andhra Pradesh", "region": "Indian East Coast", "lat": 14.2500, "lng": 80.1333, "depth": "18.5m"},
    {"id": "kakinada", "name": "Kakinada Port", "state": "Andhra Pradesh", "region": "Indian East Coast", "lat": 16.9833, "lng": 82.2833, "depth": "12.0m"},
    {"id": "vizag", "name": "Visakhapatnam Port (Vizag)", "state": "Andhra Pradesh", "region": "Indian East Coast", "lat": 17.6833, "lng": 83.3000, "depth": "16.5m"},
    {"id": "dhamra", "name": "Dhamra Port", "state": "Odisha", "region": "Indian East Coast", "lat": 20.8000, "lng": 86.9667, "depth": "18.0m"},
    {"id": "paradip", "name": "Paradip Port", "state": "Odisha", "region": "Indian East Coast", "lat": 20.2667, "lng": 86.6667, "depth": "16.0m"},
    {"id": "haldia", "name": "Haldia Dock Complex", "state": "West Bengal", "region": "Indian East Coast", "lat": 22.0333, "lng": 88.1000, "depth": "12.5m"},
    {"id": "kolkata", "name": "Syama Prasad Mookerjee Port (Kolkata)", "state": "West Bengal", "region": "Indian East Coast", "lat": 22.5500, "lng": 88.3167, "depth": "11.0m"},

    # --- Indian Island Territory Ports ---
    {"id": "port_blair", "name": "Port Blair", "state": "Andaman & Nicobar", "region": "Indian Islands", "lat": 11.6667, "lng": 92.7333, "depth": "12.0m"},

    # --- International Transshipment Hubs ---
    {"id": "singapore", "name": "Port of Singapore", "state": "Singapore", "region": "International Hubs", "lat": 1.2644, "lng": 103.8400, "depth": "18.0m"},
    {"id": "colombo", "name": "Port of Colombo", "state": "Sri Lanka", "region": "International Hubs", "lat": 6.9500, "lng": 79.8500, "depth": "18.0m"},
    {"id": "dubai", "name": "Port of Jebel Ali (Dubai)", "state": "UAE", "region": "International Hubs", "lat": 24.9833, "lng": 55.0667, "depth": "17.0m"},
    {"id": "salalah", "name": "Port of Salalah", "state": "Oman", "region": "International Hubs", "lat": 16.9500, "lng": 54.0000, "depth": "18.0m"},
    {"id": "malacca", "name": "Port of Malacca", "state": "Malaysia", "region": "International Hubs", "lat": 2.1896, "lng": 102.2501, "depth": "15.0m"},
    {"id": "chittagong", "name": "Port of Chittagong", "state": "Bangladesh", "region": "International Hubs", "lat": 22.3167, "lng": 91.8000, "depth": "10.0m"},
]
