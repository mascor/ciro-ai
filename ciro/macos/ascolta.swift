// ascolta: trascrive file audio con il riconoscimento vocale di macOS 26 (SpeechAnalyzer),
// tutto sul Mac (issue #166). Una riga JSON per file: {"file", "testo", "secondi"}.
//
//   swiftc -O -parse-as-library ascolta.swift -o ascolta
//   ./ascolta --lingua it-IT voce1.wav voce2.wav
//   ./ascolta --lingua it-IT --resta      # Ciro (#168): una richiesta JSON per riga su stdin,
//                                         # {"file": "...", "parole": ["ironworks", ...]}
import AVFoundation
import Foundation
import Speech

func errore(_ messaggio: String) -> Never {
    FileHandle.standardError.write((messaggio + "\n").data(using: .utf8)!)
    exit(1)
}

func riga(_ dati: [String: Any]) {
    let json = try! JSONSerialization.data(withJSONObject: dati, options: [.sortedKeys])
    print(String(data: json, encoding: .utf8)!)
    fflush(stdout)
}

func trascrivi(_ percorso: String, locale: Locale, parole: [String] = []) async throws -> String {
    let trascrittore = SpeechTranscriber(locale: locale, transcriptionOptions: [],
                                         reportingOptions: [], attributeOptions: [])
    let analizzatore = SpeechAnalyzer(modules: [trascrittore])
    if !parole.isEmpty {   // nomi di progetti e sessioni: aiutano a riconoscerli (#168)
        let contesto = AnalysisContext()
        contesto.contextualStrings[AnalysisContext.ContextualStringsTag.general] = parole
        try await analizzatore.setContext(contesto)
    }
    let file = try AVAudioFile(forReading: URL(fileURLWithPath: percorso))
    let raccolta = Task { () throws -> String in
        var testo = ""
        for try await risultato in trascrittore.results {
            testo += String(risultato.text.characters)
        }
        return testo
    }
    if let ultimo = try await analizzatore.analyzeSequence(from: file) {
        try await analizzatore.finalizeAndFinish(through: ultimo)
    } else {
        await analizzatore.cancelAndFinishNow()
    }
    return try await raccolta.value.trimmingCharacters(in: .whitespacesAndNewlines)
}

@main
struct Ascolta {
    static func main() async {
        var argomenti = Array(CommandLine.arguments.dropFirst())
        var lingua = "it-IT"
        if let posto = argomenti.firstIndex(of: "--lingua"), posto + 1 < argomenti.count {
            lingua = argomenti[posto + 1]
            argomenti.removeSubrange(posto...(posto + 1))
        }
        if argomenti.isEmpty { errore("uso: ascolta [--lingua it-IT] (--resta | file.wav ...)") }
        guard let locale = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: lingua)) else {
            errore("lingua non supportata: \(lingua)")
        }
        do {   // il modello della lingua si scarica una volta sola, poi resta sul Mac
            let prova = SpeechTranscriber(locale: locale, transcriptionOptions: [],
                                          reportingOptions: [], attributeOptions: [])
            if let richiesta = try await AssetInventory.assetInstallationRequest(supporting: [prova]) {
                try await richiesta.downloadAndInstall()
            }
        } catch {
            errore("modello non installato: \(error)")
        }
        if argomenti.first == "--resta" {   // Ciro: resta acceso, il modello caricato una volta
            riga(["pronto": true])
            while let testo = readLine() {
                let richiesta = (try? JSONSerialization.jsonObject(with: Data(testo.utf8))) as? [String: Any] ?? [:]
                let percorso = richiesta["file"] as? String ?? ""
                let parole = richiesta["parole"] as? [String] ?? []
                let inizio = Date()
                do {
                    let sentito = try await trascrivi(percorso, locale: locale, parole: parole)
                    riga(["file": percorso, "testo": sentito, "secondi": Date().timeIntervalSince(inizio)])
                } catch {
                    riga(["file": percorso, "testo": "", "secondi": Date().timeIntervalSince(inizio),
                          "errore": "\(error)"])
                }
            }
            return
        }
        for percorso in argomenti {
            let inizio = Date()
            do {
                let testo = try await trascrivi(percorso, locale: locale)
                riga(["file": percorso, "testo": testo, "secondi": Date().timeIntervalSince(inizio)])
            } catch {
                riga(["file": percorso, "testo": "", "secondi": Date().timeIntervalSince(inizio),
                      "errore": "\(error)"])
            }
        }
    }
}
