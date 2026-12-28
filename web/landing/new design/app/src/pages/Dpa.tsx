import LegalPage from '@/components/legal/LegalPage'
import content from '@/content/legal/dpa.md?raw'

export default function Dpa() {
  return (
    <LegalPage
      title="Data Processing Agreement"
      description="The UK GDPR Article 28 processing terms, processing details, sub-processors, transfer safeguards and security measures for My Trade Portal."
      content={content}
    />
  )
}
