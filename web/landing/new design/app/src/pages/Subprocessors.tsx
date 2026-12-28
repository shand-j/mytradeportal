import LegalPage from '@/components/legal/LegalPage'
import content from '@/content/legal/subprocessors.md?raw'

export default function Subprocessors() {
  return (
    <LegalPage
      title="Sub-processor Register"
      description="The active My Trade Portal sub-processors and service providers, processing locations, retention and international-transfer safeguards."
      content={content}
    />
  )
}
