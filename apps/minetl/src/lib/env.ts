export interface Env {
  /** Worker secret; unset => the webhook answers 503. */
  HF_WEBHOOK_SECRET?: string
}
