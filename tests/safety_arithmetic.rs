// Read operands at runtime so release and debug profiles exercise the same expression.
use std::env;

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let a: u8 = args[1].parse().unwrap();
    let b: u8 = args[2].parse().unwrap();
    let wide: u16 = args[3].parse().unwrap();
    let value = match args[0].as_str() {
        "add" => a + b,
        "sub" => a - b,
        "narrow" => wide as u8,
        "checked_add" => a.checked_add(b).expect("addition overflow"),
        "checked_sub" => a.checked_sub(b).expect("subtraction underflow"),
        "checked_narrow" => u8::try_from(wide).expect("narrowing overflow"),
        _ => panic!("unknown operation"),
    };
    println!("{value}");
}
