import manifest from "./imageManifest.json";

export interface ResolvedImage {
  src: string | null;
  alt: string;
  tier: "restaurant" | "exact" | "equivalent" | "family" | "placeholder";
  isPlaceholder: boolean;
}

type AssetEntry = { src: string; alt: string; diets: string[] };
type DishMapEntry = { asset: string | null; tier: string };

const ASSETS = manifest.assets as Record<string, AssetEntry>;
const REST_COVERS = manifest.restaurant_covers as Record<string, string | null>;
const DISH_MAPPINGS = manifest.dish_mappings as Record<string, DishMapEntry>;

export function resolveRestaurantCover(
  restaurantId: string,
  restaurantName?: string,
  cuisine?: string | null,
): ResolvedImage {
  const key = REST_COVERS[restaurantId];
  if (key && ASSETS[key]) {
    return {
      src: ASSETS[key].src,
      alt: `${ASSETS[key].alt}${restaurantName ? ` — illustrative cover for ${restaurantName}` : ""}`,
      tier: "restaurant",
      isPlaceholder: false,
    };
  }
  const cuisineKey = (cuisine || "").trim().toLowerCase().replace(/\s+/g, "-");
  if (cuisineKey && ASSETS[cuisineKey]) {
    return {
      src: ASSETS[cuisineKey].src,
      alt: ASSETS[cuisineKey].alt,
      tier: "family",
      isPlaceholder: false,
    };
  }
  return {
    src: null,
    alt: `Illustrative food placeholder for ${restaurantName || "restaurant"}`,
    tier: "placeholder",
    isPlaceholder: true,
  };
}

export function resolveDishImage(
  dishName?: string | null,
  vegType?: string | null,
): ResolvedImage {
  const norm = (dishName || "").trim().toLowerCase();
  const veg = (vegType || "veg").trim().toLowerCase();
  const exactKey = `${norm}||${veg}`;
  const entry = DISH_MAPPINGS[exactKey];

  if (entry && entry.asset && ASSETS[entry.asset]) {
    const asset = ASSETS[entry.asset];
    // Dietary-compatible check: never return a non-veg asset for a veg/egg dish
    if (veg !== "nonveg" && !asset.diets.includes("veg")) {
      return {
        src: null,
        alt: `Illustrative vegetarian placeholder for ${dishName || "dish"}`,
        tier: "placeholder",
        isPlaceholder: true,
      };
    }
    return {
      src: asset.src,
      alt: `${asset.alt} (${dishName})`,
      tier: (entry.tier as ResolvedImage["tier"]) || "exact",
      isPlaceholder: false,
    };
  }

  if (veg === "veg" && norm.includes("palak paneer")) {
    return { ...ASSETS["palak-paneer"], tier: "exact", isPlaceholder: false };
  }
  if (veg === "veg" && norm.includes("paneer tikka") && !norm.includes("salad")) {
    return { ...ASSETS["paneer-tikka"], tier: "exact", isPlaceholder: false };
  }

  return {
    src: null,
    alt: `Illustrative dish placeholder for ${dishName || "dish"}`,
    tier: "placeholder",
    isPlaceholder: true,
  };
}

export function getCuisineImage(cuisine?: string | null): ResolvedImage {
  const cuisineKey = (cuisine || "").trim().toLowerCase().replace(/\s+/g, "-");
  if (cuisineKey && ASSETS[cuisineKey]) {
    return {
      src: ASSETS[cuisineKey].src,
      alt: ASSETS[cuisineKey].alt,
      tier: "family",
      isPlaceholder: false,
    };
  }
  return {
    src: null,
    alt: "Illustrative food placeholder",
    tier: "placeholder",
    isPlaceholder: true,
  };
}

export function getDishImage(dishName?: string | null, _cuisine?: string | null, vegType?: string | null): ResolvedImage {
  return resolveDishImage(dishName, vegType);
}
