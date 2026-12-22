/** Strict TypeScript contracts aligned with FastAPI backend schemas. */

export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export const SUPPORTED_CITIES = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Pune",
  "Chennai",
] as const;

export const CANONICAL_ALLERGENS = [
  "peanut",
  "tree_nut",
  "dairy",
  "gluten",
  "soy",
  "egg",
  "shellfish",
] as const;

export interface AuthUserSummary {
  id: string;
  email: string;
  full_name: string | null;
  diet: DietType;
  allergens: string[];
  city: string | null;
  default_budget_paise: number | null;
  default_budget_rupees: number | null;
  profile_version: number;
  is_eval_user: boolean;
  is_active: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token?: string | null;
  token_type: string;
  expires_in_seconds: number;
  scope: string;
  user: AuthUserSummary;
}

export interface ProfileResponse {
  id: string;
  email: string;
  full_name: string | null;
  diet: DietType;
  allergens: string[];
  city: string | null;
  default_budget_paise: number | null;
  default_budget_rupees: number | null;
  profile_version: number;
  is_eval_user: boolean;
  updated_at: string;
}

export interface AddressResponse {
  id: string;
  label: string | null;
  address_line: string;
  city: string;
  lat: number;
  lng: number;
  is_default: boolean;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface RestaurantOut {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  safe_summary: string;
  estimated_eta_minutes: number | null;
  distance_km: number | null;
}

export interface DishOut {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price_rupees: number;
  price_paise: number;
  prep_minutes: number;
  rating: number;
  safety_note: string;
}

export interface RestaurantSearchResponse {
  items: RestaurantOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface MenuResponse {
  restaurant: RestaurantOut;
  items: DishOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface CartItemOut {
  id: string;
  dish_id: string;
  dish_name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  quantity: number;
  unit_price_paise: number;
  unit_price_rupees: number;
  line_total_paise: number;
  line_total_rupees: number;
  prep_minutes: number;
}

export interface CartOut {
  id: string | null;
  user_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  address_id: string | null;
  status: string;
  version: number;
  items: CartItemOut[];
  subtotal_paise: number;
  delivery_fee_paise: number;
  tax_paise: number;
  discount_paise: number;
  total_paise: number;
  total_rupees: number;
  eta_minutes: number | null;
  distance_km: number | null;
  is_eta_simulated: boolean;
  requires_high_value_confirm: boolean;
  constraints: Record<string, unknown>;
  safety_note: string;
  updated_at: string | null;
}

export interface PreviewLineItemOut {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price_paise: number;
  unit_price_rupees: number;
  line_total_paise: number;
  line_total_rupees: number;
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  expires_at: string;
  restaurant_id: string;
  restaurant_name: string;
  items: PreviewLineItemOut[];
  subtotal_paise: number;
  delivery_fee_paise: number;
  tax_paise: number;
  discount_paise: number;
  total_paise: number;
  total_rupees: number;
  address_snapshot: Record<string, unknown>;
  eta_minutes: number;
  prep_minutes: number;
  travel_minutes: number;
  distance_km: number;
  is_eta_simulated: boolean;
  requires_high_value_confirm: boolean;
  first_approval_status: string;
  second_approval_status: string;
  dietary_and_allergen_check: Record<string, unknown>;
}

export interface OrderItemOut {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  quantity: number;
  unit_price_paise: number;
  unit_price_rupees: number;
  line_total_paise: number;
  line_total_rupees: number;
}

export interface OrderEventOut {
  from_status: string | null;
  to_status: string;
  actor: string;
  note: string | null;
  created_at: string;
}

export interface OrderOut {
  id: string;
  user_id: string;
  restaurant_id: string;
  restaurant_name: string;
  confirmation_id: string;
  status: "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
  subtotal_paise: number;
  delivery_fee_paise: number;
  tax_paise: number;
  total_paise: number;
  total_rupees: number;
  eta_minutes: number;
  prep_minutes: number;
  travel_minutes: number;
  distance_km: number;
  is_eta_simulated: boolean;
  address_snapshot: Record<string, unknown>;
  cancellation_reason: string | null;
  placed_at: string;
  status_updated_at: string;
  items: OrderItemOut[];
  events: OrderEventOut[];
}

export interface SessionSummaryOut {
  id: string;
  title: string | null;
  context: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ChatMessageOut {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  tool_calls: Array<{ id?: string; name: string; arguments?: Record<string, unknown> }> | null;
  tool_results: Array<{ id?: string; name: string; is_error?: boolean; result?: unknown }> | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface SessionDetailOut {
  session: SessionSummaryOut;
  messages: ChatMessageOut[];
}

export interface SessionApprovalResponse {
  status: "AWAITING_HIGH_VALUE_APPROVAL" | "ORDER_PLACED";
  confirmation_id: string;
  requires_high_value_confirm: boolean;
  order: OrderOut | null;
}

export interface ParsedSSEEvent {
  id?: string;
  event: string;
  data: Record<string, unknown>;
}

export interface PreferenceCuisineStat {
  cuisine: string;
  order_count: number;
  score: number;
}

export interface PreferenceDishStat {
  dish_id: string;
  dish_name: string;
  order_count: number;
  total_quantity: number;
}

export interface PreferenceRestaurantStat {
  restaurant_id: string;
  restaurant_name: string;
  order_count: number;
}

export interface PreferenceSummaryResponse {
  user_id: string;
  personalization_enabled: boolean;
  order_count: number;
  favorite_cuisines: PreferenceCuisineStat[];
  favorite_dishes: PreferenceDishStat[];
  favorite_restaurants: PreferenceRestaurantStat[];
  typical_spice_level: number | null;
  typical_item_price_paise: number | null;
  typical_item_price_rupees: number | null;
  typical_order_total_paise: number | null;
  typical_order_total_rupees: number | null;
  reset_at: string | null;
  updated_at: string;
  safety_note: string;
}
