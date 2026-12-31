// swift-tools-version: 5.10
import PackageDescription
let package = Package(name:"AgentHubOwnerVault", platforms:[.macOS(.v13)], products:[.executable(name:"AgentHubOwnerVault",targets:["OwnerVaultApp"])], targets:[.target(name:"OwnerVaultCore",linkerSettings:[.linkedLibrary("sqlite3")]),.executableTarget(name:"OwnerVaultApp",dependencies:["OwnerVaultCore"]),.testTarget(name:"OwnerVaultCoreTests",dependencies:["OwnerVaultCore"]),.testTarget(name:"OwnerVaultAppTests",dependencies:["OwnerVaultApp","OwnerVaultCore"])])
