import { HF_ORG } from '@/lib/links'
import type { SiteStatus } from '@/lib/status.functions'

export function SiteFooter({ status }: { status: SiteStatus }) {
  return (
    <footer className="mt-24 border-t">
      <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-8 text-sm text-muted-foreground md:flex-row md:items-baseline md:gap-6 md:px-6">
        <p>
          Build <code className="font-mono text-foreground">{status.build}</code>
        </p>
        {status.origin === 'hf' && status.sha ? (
          <p>
            Edition <code className="font-mono text-foreground">{status.edition}</code> · data <code className="font-mono text-foreground">{status.sha.slice(0, 12)}</code> from{' '}
            <a className="underline underline-offset-4 hover:text-foreground" href={`${HF_ORG}/minetl`}>drksci/minetl</a>
          </p>
        ) : (
          <p>
            Preview: <code className="font-mono">drksci/minetl</code> is not on Hugging Face yet, so this page shows the catalogue as built.
          </p>
        )}
        <p className="md:ml-auto">
          <a className="underline underline-offset-4 hover:text-foreground" href="https://drksci.com">drksci</a>
        </p>
      </div>
    </footer>
  )
}
