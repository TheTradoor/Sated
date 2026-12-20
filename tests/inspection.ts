declare const process: { argv: string[], exit(code: number): never };

function inspect(reading: number, low: number, high: number): { ok: boolean } | { err: string } {
    if (low > high) return { err: "reversed_bounds" };
    return { ok: low <= reading && reading <= high };
}

const args = process.argv.slice(2);
if (args.length !== 3 || !args.every(s => /^\d+$/.test(s) && Number(s) <= 65535)) process.exit(2);
console.log(JSON.stringify(inspect(Number(args[0]), Number(args[1]), Number(args[2]))));
