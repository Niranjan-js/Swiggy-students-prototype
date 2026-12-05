export type TabKey = "dashboard" | "nutrition" | "circles" | "group" | "campusfest" | "rewards";

export interface HealthInfo {
  status: string;
  service: string;
  environment: string;
  ai_mode: string;
  gemini_configured: boolean;
  swiggy_mcp_mode: string;
  cache_backend: string;
  ws_pubsub_backend: string;
  database_ok: boolean;
}

export interface AllergyEntry {
  ingredient: string;
  severity: string;
}

export interface UserMe {
  id: string;
  email: string;
  full_name: string;
  role: string;
  campus: string;
  hostel_or_pg?: string | null;
  diet_type: string;
  allergies: AllergyEntry[];
  restrictions: string[];
  budget_min: number;
  budget_max: number;
  daily_budget_inr?: number;
  routine_mode?: string;
  meal_timing_profile?: string;
  allow_cross_college_circles?: boolean;
  healthy_streak_days?: number;
  preferred_cuisines: string[];
  taste_preferences: string[];
  meal_timings: string[];
  primary_goal: string;
  protein_preference: string;
  daily_calorie_target?: number;
}

export interface DishRec {
  item_id: string;
  name: string;
  restaurant_id: string;
  restaurant_name: string;
  category: string;
  cuisine: string;
  diet_type: string;
  price_inr: number;
  calories?: number | null;
  protein_g?: number | null;
  carbs_g?: number | null;
  fat_g?: number | null;
  fiber_g?: number | null;
  nutrition_source: string;
  ingredients_known: boolean;
  allergens: string[];
  rating: number;
  protein_per_100_inr?: number;
  routine_mode?: string;
  score: number;
  score_breakdown: Record<string, number>;
  explanation: string;
}

export interface ExcludedDish {
  item_id: string;
  name: string;
  reason: string;
}

export interface NutritionResponse {
  agent: string;
  recommendations: DishRec[];
  total_eligible?: number;
  excluded_items: ExcludedDish[];
  nutrition_estimates: Array<Record<string, unknown>>;
  missing_information: Array<Record<string, unknown>>;
  explanations: Array<{ item_id: string; name: string; why: string }>;
  safety_warnings: string[];
  scoring_formula: string;
  ai_source?: string;
  ai_latency_ms?: number;
  degraded?: boolean;
  is_synthetic?: boolean;
  data_origin?: string;
}

export interface CircleMatch {
  circle_id: string;
  name: string;
  description: string;
  campus?: string;
  is_cross_college?: boolean;
  diet_scope: string;
  budget_range_inr: number[];
  match_score: number;
  matching_reasons: string[];
}

export interface CircleMessage {
  id: string;
  sender_id: string;
  sender_name: string;
  content: string;
  moderation_status?: string;
  created_at: string;
}

export interface PollOption {
  id: string;
  label: string;
  votes?: number;
}

export interface CirclePoll {
  poll_id?: string;
  id?: string;
  question: string;
  options: PollOption[];
  is_closed: boolean;
  total_votes?: number;
  vote_counts?: Record<string, number>;
  winner?: { option_id: string; label: string; votes: number } | null;
}

export interface GroupOrderMember {
  user_id: string;
  full_name: string;
  role?: string;
  payment_ready?: boolean;
  payment_settled?: boolean;
  payable_inr?: number;
  items_subtotal_inr?: number;
  discount_share_inr?: number;
  fee_share_inr?: number;
}

export interface GroupOrderItemRow {
  id: string;
  user_id: string;
  item_id: string;
  item_name: string;
  quantity: number;
  unit_price_inr: number;
  line_total_inr: number;
}

export interface GroupOrder {
  group_id?: string;
  order_id?: string;
  restaurant_id: string;
  restaurant?: string;
  restaurant_name?: string;
  delivery_address: string;
  circle_id?: string | null;
  invite_code?: string | null;
  status: string;
  subtotal: number;
  discount: number;
  fees: number;
  final_total: number;
  applied_offer_code?: string | null;
  offer_code?: string | null;
  mcp_mode?: string;
  is_live_swiggy_order?: boolean;
  external_order_ref?: string | null;
  swiggy_reference_id?: string | null;
  members?: GroupOrderMember[];
  member_breakdown?: GroupOrderMember[];
  items: GroupOrderItemRow[];
}

export interface CampusEvent {
  id: string;
  title: string;
  description: string;
  location: string;
  campus: string;
  start_time: string;
  end_time: string;
  source_name: string;
  verification_status: string;
  food_stalls: Array<{ name: string; specialty: string; price_inr: string }>;
  circle_id?: string | null;
  member_count?: number;
}

export interface ForecastCategory {
  category: string;
  predicted_orders: number;
  lower_80: number;
  upper_80: number;
  uncertainty_std: number;
}

export interface ForecastResult {
  forecast_period: string;
  category_predictions: ForecastCategory[];
  lag_source: string;
  signals_applied: Record<string, boolean>;
  confidence_or_uncertainty: { method: string; mean_uncertainty_std: number };
  model_used: string;
  model_version: string;
  data_limitations: string[];
}

export interface DemoPersona {
  email: string;
  full_name: string;
  role: string;
  campus: string;
  hostel_or_pg?: string;
  diet_type: string;
  allergies: string[];
  budget_max: number;
  daily_budget_inr: number;
  routine_mode: string;
  protein_preference: string;
  primary_goal: string;
  allow_cross_college_circles: boolean;
  is_synthetic: boolean;
}
