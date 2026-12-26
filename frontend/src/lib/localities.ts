export interface ServiceLocality {
  id: string;
  locality: string;
  city: "Bengaluru" | "Mumbai" | "Delhi" | "Hyderabad" | "Pune" | "Chennai";
  state: string;
  pinCode: string;
  lat: number;
  lng: number;
}

export const SERVICE_LOCALITIES: ServiceLocality[] = [
  // Bengaluru
  { id: "blr-indiranagar", locality: "Indiranagar", city: "Bengaluru", state: "Karnataka", pinCode: "560038", lat: 12.9784, lng: 77.6408 },
  { id: "blr-koramangala", locality: "Koramangala 4th Block", city: "Bengaluru", state: "Karnataka", pinCode: "560034", lat: 12.9352, lng: 77.6245 },
  { id: "blr-jayanagar", locality: "Jayanagar", city: "Bengaluru", state: "Karnataka", pinCode: "560011", lat: 12.9308, lng: 77.5838 },
  { id: "blr-whitefield", locality: "Whitefield", city: "Bengaluru", state: "Karnataka", pinCode: "560066", lat: 12.9698, lng: 77.7500 },
  { id: "blr-hsr", locality: "HSR Layout", city: "Bengaluru", state: "Karnataka", pinCode: "560102", lat: 12.9116, lng: 77.6389 },
  { id: "blr-mgroad", locality: "MG Road", city: "Bengaluru", state: "Karnataka", pinCode: "560001", lat: 12.9756, lng: 77.6066 },

  // Mumbai
  { id: "bom-bandra", locality: "Bandra West", city: "Mumbai", state: "Maharashtra", pinCode: "400050", lat: 19.0596, lng: 72.8295 },
  { id: "bom-andheri", locality: "Andheri West", city: "Mumbai", state: "Maharashtra", pinCode: "400053", lat: 19.1363, lng: 72.8277 },
  { id: "bom-powai", locality: "Powai", city: "Mumbai", state: "Maharashtra", pinCode: "400076", lat: 19.1176, lng: 72.9060 },
  { id: "bom-lowerparel", locality: "Lower Parel", city: "Mumbai", state: "Maharashtra", pinCode: "400013", lat: 18.9982, lng: 72.8266 },
  { id: "bom-colaba", locality: "Colaba", city: "Mumbai", state: "Maharashtra", pinCode: "400001", lat: 18.9067, lng: 72.8147 },

  // Delhi
  { id: "del-cp", locality: "Connaught Place", city: "Delhi", state: "Delhi", pinCode: "110001", lat: 28.6315, lng: 77.2167 },
  { id: "del-hauzkhas", locality: "Hauz Khas", city: "Delhi", state: "Delhi", pinCode: "110016", lat: 28.5494, lng: 77.2001 },
  { id: "del-saket", locality: "Saket", city: "Delhi", state: "Delhi", pinCode: "110017", lat: 28.5245, lng: 77.2066 },
  { id: "del-rajouri", locality: "Rajouri Garden", city: "Delhi", state: "Delhi", pinCode: "110027", lat: 28.6422, lng: 77.1220 },
  { id: "del-dwarka", locality: "Dwarka Sector 10", city: "Delhi", state: "Delhi", pinCode: "110075", lat: 28.5823, lng: 77.0500 },

  // Hyderabad
  { id: "hyd-banjara", locality: "Banjara Hills", city: "Hyderabad", state: "Telangana", pinCode: "500034", lat: 17.4156, lng: 78.4347 },
  { id: "hyd-jubilee", locality: "Jubilee Hills", city: "Hyderabad", state: "Telangana", pinCode: "500033", lat: 17.4326, lng: 78.4071 },
  { id: "hyd-madhapur", locality: "Madhapur", city: "Hyderabad", state: "Telangana", pinCode: "500081", lat: 17.4483, lng: 78.3915 },
  { id: "hyd-gachibowli", locality: "Gachibowli", city: "Hyderabad", state: "Telangana", pinCode: "500032", lat: 17.4401, lng: 78.3489 },

  // Pune
  { id: "pnq-kp", locality: "Koregaon Park", city: "Pune", state: "Maharashtra", pinCode: "411001", lat: 18.5362, lng: 73.8940 },
  { id: "pnq-baner", locality: "Baner", city: "Pune", state: "Maharashtra", pinCode: "411045", lat: 18.5590, lng: 73.7868 },
  { id: "pnq-kothrud", locality: "Kothrud", city: "Pune", state: "Maharashtra", pinCode: "411038", lat: 18.5074, lng: 73.8077 },
  { id: "pnq-viman", locality: "Viman Nagar", city: "Pune", state: "Maharashtra", pinCode: "411014", lat: 18.5679, lng: 73.9143 },

  // Chennai
  { id: "maa-tnagar", locality: "T. Nagar", city: "Chennai", state: "Tamil Nadu", pinCode: "600017", lat: 13.0418, lng: 80.2341 },
  { id: "maa-adyar", locality: "Adyar", city: "Chennai", state: "Tamil Nadu", pinCode: "600020", lat: 13.0012, lng: 80.2565 },
  { id: "maa-annanagar", locality: "Anna Nagar", city: "Chennai", state: "Tamil Nadu", pinCode: "600040", lat: 13.0850, lng: 80.2101 },
  { id: "maa-velachery", locality: "Velachery", city: "Chennai", state: "Tamil Nadu", pinCode: "600042", lat: 12.9815, lng: 80.2180 },
];

export function haversineKm(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const r = 6371;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(a));
}

export function findNearestServiceLocality(
  lat: number,
  lng: number,
  maxDistanceKm = 35,
): { locality: ServiceLocality; distanceKm: number } | null {
  let best: { locality: ServiceLocality; distanceKm: number } | null = null;
  for (const loc of SERVICE_LOCALITIES) {
    const d = haversineKm(lat, lng, loc.lat, loc.lng);
    if (!best || d < best.distanceKm) {
      best = { locality: loc, distanceKm: d };
    }
  }
  if (!best || best.distanceKm > maxDistanceKm) {
    return null;
  }
  return best;
}
