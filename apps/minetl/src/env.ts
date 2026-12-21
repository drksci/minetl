export interface Env {
  /** Worker secret; unset => the webhook answers 503. */
  HF_WEBHOOK_SECRET?: string
  /** Short git commit of the build, passed by the npm deploy scripts. */
  BUILD_COMMIT?: string
}
