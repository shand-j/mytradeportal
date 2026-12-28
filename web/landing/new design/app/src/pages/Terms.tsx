import LegalPage from '@/components/legal/LegalPage'
import content from '@/content/legal/terms.md?raw'

export default function Terms() {
  return (
    <LegalPage
      title="Terms & Conditions"
      description="Business terms for My Trade Portal subscriptions, AI drafting, payments, cancellation and data export."
      content={content}
    />
  )
}
