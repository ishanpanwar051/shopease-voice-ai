export interface OverviewData {
  tenant_name: string;
  is_platform_admin: boolean;
  dataset_notice: string;
  total_customers: number;
  high_risk_customers: number;
  critical_tickets: number;
  sentiment_distribution: Record<string, number>;
  churn_risk_distribution: Record<string, number>;
  priority_distribution: Record<string, number>;
  active_drift_alert: boolean;
  latest_drift: {
    task_name: string;
    drift_share: number;
    overall_drift_detected: boolean;
    created_at: string | null;
  } | null;
  latest_rag_eval: {
    config_name: string;
    recall_at_k: number;
    mrr: number;
    ndcg_at_k: number;
    faithfulness: number;
    num_cases: number;
  } | null;
  model_snapshots: {
    churn: { winner: string; version: string; test_roc_auc: number; is_experimental: boolean } | null;
    ticket_priority: { winner: string; version: string; test_macro_f1: number; is_experimental: boolean } | null;
  };
}

export interface ChurnCustomerRow {
  customer_id: number;
  name: string;
  phone: string;
  email: string;
  churn_probability: number | null;
  risk_category: string;
  reasons: { feature: string; label: string; value: number | null; shap_impact: number; reason: string }[];
  recommended_action: string;
  model_version: string;
  dataset_source: string;
  predicted_at: string | null;
}

export interface SentimentHistory {
  sentiment_breakdown: { name: string; value: number }[];
  emotion_breakdown: { name: string; value: number }[];
  urgency_breakdown: { name: string; value: number }[];
  recent: {
    id: number;
    source_type: string;
    text_preview: string;
    language: string;
    sentiment: string;
    emotion: string;
    urgency: string;
    confidence: number;
    model_version: string;
    created_at: string | null;
  }[];
}

export interface PriorityPredItem {
  id: number;
  ticket_id: number | null;
  predicted_priority: string;
  probabilities: Record<string, number>;
  top_features: { feature: string; impact: number }[];
  escalate_recommended: boolean;
  confidence: number;
  model_version: string;
  dataset_source: string;
  created_at: string | null;
}

export interface ModelPerfData {
  churn: {
    winner_model: string;
    version: string;
    dataset_source: string;
    is_experimental: boolean;
    split_sizes: Record<string, number>;
    comparison: Record<string, { cv_roc_auc: number; val_metrics: Record<string, unknown> }>;
    holdout_test_metrics: Record<string, unknown>;
    global_shap_importance: { feature: string; mean_abs_shap: number }[];
    mlflow_run_id?: string;
  } | null;
  ticket_priority: {
    winner_model: string;
    version: string;
    dataset_source: string;
    is_experimental: boolean;
    split_sizes: Record<string, number>;
    comparison: Record<string, { cv_macro_f1: number; val_metrics: Record<string, unknown> }>;
    holdout_test_metrics: {
      macro_f1: number;
      weighted_f1: number;
      macro_precision: number;
      macro_recall: number;
      critical_recall: number;
      confusion_matrix_labels: string[];
      confusion_matrix: number[][];
      per_class: Record<string, { precision: number; recall: number; f1: number; support: number }>;
    };
    top_features: { feature: string; importance: number }[];
    mlflow_run_id?: string;
  } | null;
  sentiment: {
    engine: string;
    model_version: string;
    num_samples: number;
    sentiment_accuracy: number;
    sentiment_macro_f1: number;
    emotion_macro_f1: number;
    urgency_macro_f1: number;
    confusion_matrix_labels: string[];
    confusion_matrix: number[][];
    per_language: Record<string, { count: number; accuracy: number; macro_f1: number }>;
    disclaimer: string;
  } | null;
}

export interface RegistryData {
  is_platform_admin: boolean;
  models: {
    id: number;
    task_name: string;
    model_name: string;
    version: string;
    mlflow_run_id: string;
    status: string;
    dataset_source: string;
    is_experimental: boolean;
    metrics: Record<string, unknown>;
    approved_by: string;
    approval_note: string;
    created_at: string | null;
  }[];
  datasets: {
    id: number;
    name: string;
    version: string;
    source_type: string;
    row_count: number;
    sha256_hash: string;
    notes: string;
  }[];
}

export interface DriftReport {
  id: number;
  task_name: string;
  reference_dataset_version: string;
  sample_count: number;
  overall_drift_detected: boolean;
  drift_share: number;
  feature_drifts: Record<
    string,
    { psi: number; ks_stat: number; p_value: number; severity: string; drifted: boolean; ref_mean: number; cur_mean: number }
  >;
  report_engine: string;
  created_at: string | null;
}

export interface RagEvalRow {
  id: number;
  run_name: string;
  config_name: string;
  dataset_version: string;
  num_cases: number;
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
  ndcg_at_k: number;
  context_precision: number;
  context_recall: number;
  faithfulness: number;
  answer_relevancy: number;
  hallucination_risk_rate: number;
  failures: {
    case_id: string;
    query: string;
    language: string;
    expected: string[];
    top_hits: string[];
    rank: number | null;
    faithfulness: number;
    hallucination_risk: number;
  }[];
  created_at: string | null;
}

export interface UnifiedInsight {
  customer: { id: number; name: string; phone: string; email: string; preferred_language: string };
  order_summary: { total_orders: number; total_spend: number; delayed_shipments: number; cancelled_orders: number };
  latest_churn: {
    churn_probability: number;
    risk_category: string;
    reasons: { label: string; reason: string; shap_impact: number }[];
    recommended_action: string;
    dataset_source: string;
  } | null;
  tickets: { id: number; ticket_number: string; subject: string; priority: string; status: string }[];
}
