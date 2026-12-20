// Interface for the cross-language inspection fixture. Invalid CLI input exits with status 2.
fn inspect(reading: u16, low: u16, high: u16) -> Result<bool, &'static str> {
    if low > high { return Err("reversed_bounds"); }
    Ok((low..=high).contains(&reading))
}

fn main() {
    let values: Result<Vec<u16>, _> = std::env::args().skip(1).map(|arg| arg.parse()).collect();
    let Ok(values) = values else { std::process::exit(2) };
    let [reading,low,high] = values[..] else { std::process::exit(2) };
    match inspect(reading,low,high) {
        Ok(v) => println!("{{\"ok\":{v}}}"),
        Err(e) => println!("{{\"err\":\"{e}\"}}"),
    }
}
