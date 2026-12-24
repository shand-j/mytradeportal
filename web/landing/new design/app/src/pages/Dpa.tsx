import source from '../../../../../../docs/legal/02_UK_GDPR_DPA.md?raw'
import LegalPage from './LegalPage'

export default function Dpa() {
  return (
    <LegalPage
      title="Data Processing Agreement — My Trade Portal"
      description="UK GDPR Article 28 data processing terms for trade businesses using My Trade Portal."
      source={source}
    />
  )
}
