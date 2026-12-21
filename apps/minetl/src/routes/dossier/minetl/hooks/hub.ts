// POST /dossier/minetl/hooks/hub: the Hugging Face webhook (docs/minetl/ARCHITECTURE.md section 11). Checked against
// the HF_WEBHOOK_SECRET Worker secret; refreshes the cached current commit so a new edition shows within seconds.
import { createFileRoute } from '@tanstack/react-router'
import { env } from 'cloudflare:workers'
import { handleWebhook } from '@/lib/webhook'
import { deps } from '@/lib/deps.server'

export const Route = createFileRoute('/dossier/minetl/hooks/hub')({
  server: { handlers: { POST: ({ request }) => handleWebhook(request, env, deps()) } },
})
