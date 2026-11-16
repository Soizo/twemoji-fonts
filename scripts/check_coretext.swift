// Optional macOS integration check: swift scripts/check_coretext.swift dist/TwemojiClean.ttf
import Foundation
import CoreText
let url = URL(fileURLWithPath: CommandLine.arguments[1])
var error: Unmanaged<CFError>?
CTFontManagerRegisterFontsForURL(url as CFURL, .process, &error)
let descriptors = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as! [CTFontDescriptor]
let font = CTFontCreateWithFontDescriptor(descriptors[0], 40, nil)
let expectedName = CTFontCopyPostScriptName(font) as String
func fontsFor(_ text: String) -> [String] {
    let attributed = NSAttributedString(string: text, attributes: [NSAttributedString.Key(kCTFontAttributeName as String):font])
    let line = CTLineCreateWithAttributedString(attributed)
    return (CTLineGetGlyphRuns(line) as! [CTRun]).map { run in
        let attributes = CTRunGetAttributes(run) as NSDictionary
        return CTFontCopyPostScriptName(attributes[kCTFontAttributeName] as! CTFont) as String
    }
}
for character in "#*0123456789" {
    let plain = String(character)
    let keycap = plain + "\u{FE0F}\u{20E3}"
    precondition(!fontsFor(plain).contains(expectedName), "Ordinary character intercepted: \(plain)")
    precondition(fontsFor(keycap) == [expectedName], "Keycap fell back: \(keycap)")
    print("PASS \(plain): text fallback; \(keycap): \(expectedName)")
}
let heart = "\u{2764}"
let emojiHeart = heart + "\u{FE0F}"
precondition(!fontsFor(heart).contains(expectedName), "Bare text-presentation character intercepted: \(heart)")
precondition(fontsFor(emojiHeart) == [expectedName], "Qualified emoji fell back: \(emojiHeart)")
print("PASS \(heart): text fallback; \(emojiHeart): \(expectedName)")
precondition(!fontsFor(" ").contains(expectedName), "Space intercepted")
precondition(fontsFor("😀") == [expectedName], "Emoji fell back")
precondition(fontsFor("\u{E50A}") == [expectedName], "Shibuya 109 fell back")
print("PASS space, normal emoji, Shibuya 109")
