import Foundation

/// "What is 25 times 48", "20 percent of 340".
enum Sums {
    private static let asked = Shape(#"(?:(?<how>calculate|work out|what(?:'s| is)|how much is|add up|add) )?(?<sum>.+?)(?: equals?)?"#)
    private static let signs = [(#"\bmultiplied by\b|\btimes\b|×|(?<=\d) ?x ?(?=\d)"#, "*"), (#"\bdivided by\b|\bover\b|÷"#, "/"),
                                (#"\bplus\b"#, "+"), (#"\bminus\b|–|−"#, "-"), (#"(?<=\d),(?=\d{3}\b)"#, ""),
                                (#"(\d[\d.]*) ?(?:percent|per cent|%) of\b"#, "$1/100*")]

    static func answer(_ request: String) -> String? {
        guard let parts = asked.match(request), var sum = parts["sum"] else { return nil }
        if parts["how"]?.lowercased().hasPrefix("add") == true { sum = sum.replacing(#"\b(?:and|to)\b"#, with: "+") }
        for (said, sign) in signs { sum = sum.replacing(said, with: sign) }
        let plain = sum.replacingOccurrences(of: " ", with: "")
        guard Shape(#"[\d.+\-*/()]+"#).fits(plain), plain.has(#"\d.*[+\-*/].*\d"#),
              !(parts["how"] == nil && Shape(#"[\d ]+(?:[-/.] ?\d+ ?)+"#).fits(request)) else { return nil }  // a date or a number
        var rest = Substring(plain)
        guard let value = terms(&rest), rest.isEmpty else { return nil }
        guard value.isFinite else { return "Nothing can be divided by zero." }
        let shown = NumberFormatter()
        (shown.numberStyle, shown.maximumFractionDigits, shown.locale) = (.decimal, 6, Locale(identifier: "en_US"))
        let said = sum.replacing(#"([\d.]+)/100\*"#, with: "$1% of ").replacing(#" *\* *"#, with: " × ").replacing(#" */ *"#, with: " ÷ ")
            .replacing(#" *\+ *"#, with: " + ").replacing(#"(?<=\d) *- *"#, with: " - ").replacing(#"\s+"#, with: " ")
        return "\(said) = \(shown.string(from: NSNumber(value: value)) ?? "\(value)")"
    }

    private static func terms(_ text: inout Substring) -> Double? {
        guard var value = factors(&text) else { return nil }
        while let sign = text.first, "+-".contains(sign) {
            text.removeFirst()
            guard let next = factors(&text) else { return nil }
            value = sign == "+" ? value + next : value - next
        }
        return value
    }

    private static func factors(_ text: inout Substring) -> Double? {
        guard var value = one(&text) else { return nil }
        while let sign = text.first, "*/".contains(sign) {
            text.removeFirst()
            guard let next = one(&text) else { return nil }
            value = sign == "*" ? value * next : value / next
        }
        return value
    }

    private static func one(_ text: inout Substring) -> Double? {
        if text.first == "-" { text.removeFirst(); return one(&text).map { -$0 } }
        if text.first == "(" {
            text.removeFirst()
            guard let value = terms(&text), text.first == ")" else { return nil }
            text.removeFirst()
            return value
        }
        let digits = text.prefix { $0.isNumber || $0 == "." }
        text.removeFirst(digits.count)
        return Double(digits)
    }
}
