export type ServiceSource = 'platform' | 'personal';
export type LedgerState = 'held' | 'settled' | 'released' | 'credited' | 'debited' | 'review';

export interface ServiceOptions {
  source: ServiceSource;
  keys: string[];
  models: string[];
  tools: string[];
  prices: Record<string, number>;
}

export interface Usage {
  model: string;
  source: ServiceSource;
  input_tokens: number | null;
  output_tokens: number | null;
  amount: number;
  state: string;
}

export interface OperatingConfig {
  registration_open: boolean;
  gift: number;
  max_upload_mb: number;
  max_storage_mb: number;
  max_parallel: number;
  max_output_tokens: number;
  models: string[];
  default_model: string;
  tools: string[];
  prices: Record<string, number>;
  mail_from: string;
  mail_host: string;
  mail_port: number;
  mail_user: string;
}

export interface AdminOverview {
  users: { id: string; username: string; email: string; role: string; is_active: boolean; credits: number; held_credits: number }[];
  codes: { id: string; batch: string; amount: number; expires_at: string; state: string; redeemed_by: string | null }[];
  audit: { actor_id: string; action: string; detail: unknown; created_at: string }[];
  stats: { runs: number; input_tokens: number; output_tokens: number; spent: number };
  reviews: { id: string; user_id: string; model: string; amount: number; created_at: string }[];
  config: OperatingConfig;
  keys: string[];
  catalog: string[];
}
