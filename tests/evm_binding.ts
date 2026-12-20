import { decodeFunctionResult, encodeFunctionData } from 'viem'
import { abi } from './reserve.js'

const data = encodeFunctionData({ abi, functionName: 'reserve', args: [12n, 5n] })
const hexWord = (n: bigint) => n.toString(16).padStart(64, '0')
if (data !== '0xd342ee0e' + hexWord(12n) + hexWord(5n)) {
  throw new Error('reserve calldata differs from the Ethereum ABI')
}
const remaining: bigint = decodeFunctionResult({
  abi, functionName: 'reserve', data: `0x${hexWord(7n)}`,
})
if (remaining !== 7n) throw new Error('invalid reservation result')

// Compile-time negative controls for the generated literal ABI.
function checkTypes() {
  // @ts-expect-error reserve requires a pair of uint64 arguments
  encodeFunctionData({ abi, functionName: 'reserve', args: [12n] })
  // @ts-expect-error stock quantities are integers
  encodeFunctionData({ abi, functionName: 'reserve', args: ['12', '5'] })
}
