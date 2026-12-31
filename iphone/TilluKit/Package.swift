// swift-tools-version: 6.2
import PackageDescription

let package = Package(
    name: "TilluKit",
    platforms: [.iOS(.v26), .macOS(.v14)],
    products: [.library(name: "TilluKit", targets: ["TilluKit"])],
    targets: [
        .target(name: "TilluKit"),
        .testTarget(name: "TilluKitTests", dependencies: ["TilluKit"]),
    ],
    swiftLanguageModes: [.v5]
)
