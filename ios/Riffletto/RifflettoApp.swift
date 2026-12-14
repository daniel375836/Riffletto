import SwiftUI
import AVKit

@main struct RifflettoApp: App {
    var body: some Scene { WindowGroup { ContentView().preferredColorScheme(.dark) } }
}
struct Recording: Codable { var title: String; var channel: String }
struct Song: Codable, Identifiable {
    var id: String; var title: String; var artist: String
    var candidates: [Recording]; var choice: Int?; var status: String
    var audio_id: String?
}
struct Snapshot: Codable { var busy: Bool; var message: String; var error: String; var rows: [Song] }
@MainActor final class Library: ObservableObject {
    @Published var address = ""
    @Published var key = ""
    @Published var songs: [Song] = []
    @Published var message = "Connect to Riffletto on your laptop."
    @Published var busy = false
    @Published var files: [URL] = []
    let folder = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    init() { refreshFiles() }
    func refreshFiles() { files = ((try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []).filter { $0.pathExtension == "m4a" } }
    func request(_ path: String, body: [String: Any]? = nil) async throws -> Data {
        guard let base = URL(string: address), ["http", "https"].contains(base.scheme ?? ""), base.host != nil,
              let url = URL(string: path, relativeTo: base) else { throw URLError(.badURL) }
        var request = URLRequest(url: url); request.timeoutInterval = 60
        request.setValue("Bearer " + key, forHTTPHeaderField: "Authorization")
        if let body { request.httpMethod = "POST"; request.httpBody = try JSONSerialization.data(withJSONObject: body); request.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw NSError(domain: "Riffletto", code: 1, userInfo: [NSLocalizedDescriptionKey: String(data: data, encoding: .utf8) ?? "Connection failed"])
        }
        return data
    }
    func run(_ path: String, body: [String: Any]) async {
        guard !busy else { return }; busy = true
        defer { busy = false }
        do {
            _ = try await request(path, body: body)
            while true {
                try await Task.sleep(for: .seconds(1))
                let state = try JSONDecoder().decode(Snapshot.self, from: await request("/api/state"))
                message = state.message
                if !state.busy {
                    songs = state.rows
                    if !state.error.isEmpty { message = state.error }
                    break
                }
            }
        } catch { message = error.localizedDescription }
    }
    func download() async {
        let rows: [[String: Any]] = songs.compactMap { song in
            guard let choice = song.choice else { return nil }
            return ["id": song.id, "choice": choice, "title": song.title, "artist": song.artist]
        }
        await run("/api/download", body: ["rows": rows])
        for song in songs {
            guard let id = song.audio_id else { continue }
            do {
                let data = try await request("/api/audio/" + id)
                let name = (song.title + " - " + song.artist).replacingOccurrences(of: "/", with: "_")
                let destination = folder.appendingPathComponent(name + ".m4a")
                if !FileManager.default.fileExists(atPath: destination.path) { try data.write(to: destination, options: .atomic) }
            } catch { message = error.localizedDescription }
        }
        refreshFiles()
    }
}
struct ContentView: View {
    @StateObject private var model = Library()
    @State private var text = ""
    @State private var player: AVPlayer?
    var body: some View {
        NavigationStack {
            List {
                Section("Connect to laptop") {
                    TextField("http://laptop-address:port", text: $model.address).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Pairing key", text: $model.key)
                    Text("Open Connect iPhone in the desktop app. Use the same trusted Wi-Fi.").font(.caption)
                }
                Section("Add music") {
                    TextEditor(text: $text).frame(minHeight: 100)
                    Button("Find Recordings All") { Task { await model.run("/api/search", body: ["text": text]) } }.disabled(model.busy)
                    Button("Download selected to iPhone") { Task { await model.download() } }.disabled(model.busy)
                    Text(model.message).font(.caption)
                    if model.busy { ProgressView() }
                }
                ForEach($model.songs) { $song in
                    Section {
                        TextField("Title", text: $song.title)
                        TextField("Artist", text: $song.artist)
                        Picker("Recording", selection: $song.choice) {
                            Text("Don’t Download").tag(nil as Int?)
                            ForEach(song.candidates.indices, id: \.self) { index in
                                Text(song.candidates[index].title + " · " + song.candidates[index].channel).tag(index as Int?)
                            }
                        }
                        Text(song.status).font(.caption)
                    }.disabled(model.busy)
                }
                Section("On this iPhone") {
                    ForEach(model.files, id: \.self) { file in
                        HStack {
                            Button(file.deletingPathExtension().lastPathComponent) { player = AVPlayer(url: file); player?.play() }
                            ShareLink(item: file) { Image(systemName: "square.and.arrow.up") }
                        }
                    }
                    if let player { VideoPlayer(player: player).frame(height: 100) }
                }
            }.navigationTitle("Riffletto")
        }
    }
}
