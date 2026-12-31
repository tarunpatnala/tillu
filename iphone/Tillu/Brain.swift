import FoundationModels

/// Apple's language model on this phone. It only writes words: a request that the rules can check, or an answer to read.
@MainActor
final class Brain {
    enum Reading { case request(String), answer(String), nothing(String) }

    @Generable
    struct Written {
        @Guide(description: "The same request in one of the known forms, with the user's own words in it. Empty when it is a question or fits none.")
        var request: String
        @Guide(description: "For a question or small talk, a short answer of one or two sentences. Empty when there is a request.")
        var answer: String
    }

    private static let forms = """
        You turn what a user says to a phone assistant into one of these forms, or answer it when it is a question.
        Forms: set a timer for 10 minutes | set an alarm for 6 am tomorrow | remind me to TEXT tomorrow at 5 pm | add an event on Friday at 3 pm called TITLE \
        | take a note saying TEXT | open APP | search APP for WORDS | play SONG on APP | directions to PLACE | call NAME | send a message to NAME saying TEXT \
        | send an email to NAME about TEXT | turn on the torch | set the brightness to 50 percent | pause the music | how much battery is left
        Use names, times and words exactly as the user said them. Never invent a name, a time or a text. If something is missing, leave it out.
        """

    func read(_ said: String) async -> Reading {
        guard case .available = SystemLanguageModel.default.availability else {
            return .nothing("I don't know how to do that. On an iPhone with Apple Intelligence turned on, I would understand more. Say “what can you do” for examples.")
        }
        do {
            let written = try await LanguageModelSession(instructions: Self.forms).respond(to: said, generating: Written.self).content
            if !written.request.isEmpty { return .request(written.request) }
            return written.answer.isEmpty ? .nothing("I don't know how to do that.") : .answer(written.answer)
        } catch {
            return .nothing("I could not work that out. Please say it in another way.\(Trouble.detail(error))")
        }
    }
}
