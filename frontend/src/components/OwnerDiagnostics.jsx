import DataChecks from './DataChecks'
import FundsSourceCheck from './FundsSourceCheck'
import Automation from './Automation'
import SecIdentity from './SecIdentity'

export default function OwnerDiagnostics() {
  return <><Automation /><DataChecks /><FundsSourceCheck /><SecIdentity /></>
}
