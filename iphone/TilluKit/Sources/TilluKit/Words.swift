import Foundation

/// A pattern that has to fit all of a text, whatever its capitals. Parts are read by name, and a name may be used twice.
struct Shape {
    private let expression: NSRegularExpression

    init(_ pattern: String) {
        // The patterns are written in this package, so a mistake in one shows in the first test.
        expression = try! NSRegularExpression(pattern: "^(?:\(Self.numbered(pattern)))$", options: [.caseInsensitive, .dotMatchesLineSeparators])
    }

    /// NSRegularExpression wants each name only once, so the second "how" becomes "howAgain2".
    private static func numbered(_ pattern: String) -> String {
        var (seen, parts) = ([String: Int](), pattern.components(separatedBy: "(?<"))
        for n in parts.indices.dropFirst() {
            guard let end = parts[n].firstIndex(of: ">"), parts[n].first?.isLetter == true else { continue }  // else it looks back
            let name = String(parts[n][..<end])
            seen[name, default: 0] += 1
            if seen[name]! > 1 { parts[n] = "\(name)Again\(seen[name]!)" + parts[n][end...] }
        }
        return parts.joined(separator: "(?<")
    }

    func match(_ text: String) -> Parts? {
        let all = NSRange(text.startIndex..., in: text)
        return expression.firstMatch(in: text, range: all).map { Parts(text: text, found: $0) }
    }

    func fits(_ text: String) -> Bool { match(text) != nil }
}

struct Parts {
    let text: String
    let found: NSTextCheckingResult

    subscript(name: String) -> String? {
        for n in 1... {
            let name = n == 1 ? name : "\(name)Again\(n)"
            // Asking for a name that the pattern does not have is an error in some versions of Foundation.
            guard found.regularExpression?.pattern.contains("(?<\(name)>") == true else { return nil }
            let range = found.range(withName: name)
            guard range.location != NSNotFound, let there = Range(range, in: text) else { continue }
            let part = text[there].trimmingCharacters(in: .whitespaces)
            if !part.isEmpty { return part }
        }
        return nil
    }
}

extension String {
    /// Every place where the pattern fits, replaced.
    func replacing(_ pattern: String, with new: String) -> String {
        replacingOccurrences(of: pattern, with: new, options: [.regularExpression, .caseInsensitive])
    }

    func has(_ pattern: String) -> Bool {
        range(of: pattern, options: [.regularExpression, .caseInsensitive]) != nil
    }

    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }

    var capitalisedFirst: String { prefix(1).uppercased() + dropFirst() }

    /// Without polite words and signs around it, but with its capitals: "Hey Tillu, can you call Mom please?" is "call Mom".
    var core: String {
        var text = replacingOccurrences(of: "’", with: "'").replacing(#"\s+"#, with: " ").trimmed
        let start = #"^(?:(?:ok|okay|hey|please|can you|could you|will you|would you|i want you to|i'd like you to|just)\b[ ,]*)+"#
        for _ in 0..<2 {
            text = text.replacing(start, with: "").replacing(#"[ ,]+(?:please|for me|right now|thanks)[ .!?,]*$"#, with: "")
                .trimmingCharacters(in: CharacterSet(charactersIn: " .!?,"))
        }
        return text
    }

    /// Small letters and no signs, to compare names.
    var bare: String {
        folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil).lowercased()
            .replacing(#"[^a-z0-9+]"#, with: "")
    }
}

/// Numbers as they are said.
enum Number {
    static let small = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                        "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
    static let tens = ["twenty": 20.0, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
                       "ninety": 90]
    static let pattern = #"(?:\d+(?:\.\d+)?|(?:"# + tens.keys.sorted().joined(separator: "|") + ")(?:[ -](?:"
        + small[1...9].joined(separator: "|") + "))?|half an?|an?|" + small.sorted { $0.count > $1.count }.joined(separator: "|") + ")"

    static func value(_ said: String) -> Double? {
        let text = said.lowercased().trimmed
        if let number = Double(text) { return number }
        if text == "a" || text == "an" { return 1 }
        if text.hasPrefix("half") { return 0.5 }
        if let n = small.firstIndex(of: text) { return Double(n) }
        let parts = text.split(whereSeparator: { " -".contains($0) }).map(String.init)
        guard let first = parts.first, let ten = tens[first] else { return nil }
        return ten + (parts.count > 1 ? Double(small.firstIndex(of: parts[1]) ?? 0) : 0)
    }
}

/// How long something takes: "an hour and a half", "90 seconds".
public enum Length {
    private static let units = ["sec": 1.0, "min": 60, "hou": 3600]
    static let part = "(?:\(Number.pattern))(?: and a half)?[ -]?(?:seconds?|secs?|minutes?|mins?|hours?)(?: and a half)?"
    static let pattern = "\(part)(?:,? (?:and )?\(part))*"

    /// Seconds, or nil when it is no length or an absurd one.
    static func seconds(_ said: String) -> Int? {
        guard Shape(pattern).fits(said) else { return nil }
        let each = try! NSRegularExpression(
            pattern: "(\(Number.pattern))( and a half)?[ -]?(sec|min|hou)[a-z]*( and a half)?", options: .caseInsensitive)
        var total = 0.0
        for found in each.matches(in: said, range: NSRange(said.startIndex..., in: said)) {
            func part(_ n: Int) -> String? { Range(found.range(at: n), in: said).map { String(said[$0]) } }
            guard let number = part(1).flatMap(Number.value), let unit = part(3).flatMap({ units[$0.lowercased()] }) else { return nil }
            total += (number + (part(2) ?? part(4) != nil ? 0.5 : 0)) * unit
        }
        return total >= 1 && total <= 24 * 3600 ? Int(total.rounded()) : nil
    }

    public static func words(_ seconds: Int) -> String {
        let amounts = [(seconds / 3600, "hour"), (seconds % 3600 / 60, "minute"), (seconds % 60, "second")]
        let parts = amounts.filter { $0.0 > 0 }.map { "\($0.0) \($0.1)\($0.0 == 1 ? "" : "s")" }
        return parts.count < 2 ? parts.joined() : parts.dropLast().joined(separator: ", ") + " and " + parts.last!
    }
}
