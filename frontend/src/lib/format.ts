import type { DietType } from "./types";

export const DIET_OPTIONS: Array<{ value: DietType; label: string; description: string }> = [
  { value: "veg", label: "Vegetarian", description: "Only vegetarian dishes (veg_type = veg)" },
  { value: "jain", label: "Jain", description: "Only Jain-friendly vegetarian dishes" },
  { value: "eggetarian", label: "Eggetarian", description: "Vegetarian and egg dishes" },
  { value: "nonveg", label: "Non-Vegetarian", description: "All supported dish categories" },
];

export const ALLERGEN_LABELS: Record<string, string> = {
  peanut: "Peanut",
  tree_nut: "Tree Nut",
  dairy: "Dairy",
  gluten: "Gluten",
  soy: "Soy",
  egg: "Egg",
  shellfish: "Shellfish",
};

export const CITY_CENTROIDS: Record<string, { lat: number; lng: number }> = {
  Bengaluru: { lat: 12.9716, lng: 77.5946 },
  Mumbai: { lat: 19.076, lng: 72.8777 },
  Delhi: { lat: 28.6139, lng: 77.209 },
  Hyderabad: { lat: 17.385, lng: 78.4867 },
  Pune: { lat: 18.5204, lng: 73.8567 },
  Chennai: { lat: 13.0827, lng: 80.2707 },
};

export function formatRupeesFromPaise(paise: number): string {
  const rupees = paise / 100;
  return `₹${Number.isInteger(rupees) ? rupees.toLocaleString("en-IN") : rupees.toFixed(2)}`;
}

export function formatRupees(rupees: number): string {
  return `₹${Number.isInteger(rupees) ? rupees.toLocaleString("en-IN") : rupees.toFixed(2)}`;
}

export function formatAllergen(value: string): string {
  return ALLERGEN_LABELS[value] ?? value.replace(/_/g, " ");
}

export function formatPriceBand(band: number): string {
  if (band <= 1) return "₹ Budget";
  if (band === 2) return "₹₹ Mid-range";
  return "₹₹₹ Premium";
}
