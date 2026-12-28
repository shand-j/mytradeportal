import LegalPage from '@/components/legal/LegalPage'
import content from '@/content/legal/privacy.md?raw'

export default function Privacy() {
  return (
    <LegalPage
      title="Privacy Notice"
      description="How My Trade Portal Limited processes account, customer, AI, payment and support data under UK GDPR."
      content={content}
    />
  )
}
