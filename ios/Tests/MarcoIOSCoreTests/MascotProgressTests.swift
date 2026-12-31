// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import Foundation
import XCTest
@testable import MarcoIOSCore

final class MascotProgressTests: XCTestCase {
    func testStarterCanBeAnyOneButNeverTwoAndBothGoalsAreRequired() throws {
        for id in UserProfile.presetAvatarIds {
            var state = MascotProgress()
            XCTAssertFalse(state.choose("unknown"))
            XCTAssertTrue(state.choose(id))
            let others = UserProfile.presetAvatarIds.filter { $0 != id }
            for other in others { XCTAssertFalse(state.choose(other)) }
            XCTAssertEqual(state.selected, id)
            state.record(milliseconds: 30_000, work: "same", episode: "1/3")
            state.record(milliseconds: 30_000, work: "same", episode: "1/3")
            XCTAssertEqual(state.episodes, 1)
            XCTAssertFalse(state.canChoose(others[0]))
            for _ in 0..<59 { state.record(milliseconds: 60_000, work: "same", episode: "1/3") }
            XCTAssertEqual(state.episodes, 1)
            XCTAssertTrue(state.choose(others[0]))
            XCTAssertTrue(state.choose(id))
            XCTAssertFalse(state.canChoose(others[1]))
            XCTAssertEqual(state.starter, id)
            let saved = try JSONEncoder().encode(state)
            XCTAssertEqual(try JSONDecoder().decode(MascotProgress.self, from: saved), state)
            XCTAssertFalse(String(decoding: saved, as: UTF8.self).contains("same"))
        }
    }

    func testOnlyRealEpisodesUnlockAndAllTiersReachable() {
        XCTAssertEqual(MascotProgress.episodeID(name: "S02E05.1080p", index: 4, count: 12), "2/5")
        XCTAssertEqual(MascotProgress.episodeID(name: "第5集", index: 3, count: 10), "1/5")
        XCTAssertNil(MascotProgress.episodeID(name: "正片", index: 0, count: 1))
        XCTAssertNil(MascotProgress.episodeID(name: "原画", index: 0, count: 2))
        XCTAssertNil(MascotProgress.episodeID(name: "1080P", index: 1, count: 2))
        XCTAssertEqual(MascotProgress.episodeID(name: " 05 ", index: 1, count: 8), "1/5")
        var state = MascotProgress(milliseconds: 80 * 3_600_000)
        let ids = UserProfile.presetAvatarIds
        XCTAssertTrue(state.choose(ids[3]))
        XCTAssertFalse(state.canChoose(ids[0]))
        for i in 1...60 { state.record(milliseconds: 60_000, work: "show", episode: "1/\(i)") }
        XCTAssertTrue(ids.allSatisfy { state.canChoose($0) })
    }

    func testStorageRejectsStaleOrPrivatePlaybackAndPersistsChoice() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let suite = UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        let store = IOSStorageManager(storageDirectory: directory, keychain: InMemoryKeychainStore(), defaults: defaults)
        defer {
            store.flushPendingDiskWrites()
            try? FileManager.default.removeItem(at: directory)
            defaults.removePersistentDomain(forName: suite)
        }
        let config = CmsConfig()
        let item = WatchHistoryItem(site: "emby://public", id: "series", title: "Movie", position: 4_000_000)
        let credits = ViewingCredits(workID: "work", genres: [], actors: [], directors: [])
        func sample() {
            store.recordViewing(item, credits: credits, milliseconds: 60_000, ending: Date(),
                                config: config, episodeID: "1/1")
        }
        let ids = UserProfile.presetAvatarIds
        sample()
        XCTAssertTrue(store.chooseMascot(ids[1], config: config, inPrivateSpace: false))
        store.upsertWatchHistory(item)
        sample()
        store.setActiveSpace(isPrivate: true)
        sample()
        XCTAssertFalse(store.chooseMascot(ids[0], config: config, inPrivateSpace: false))
        XCTAssertNil(store.mascotProgress(config: config).selected)
        XCTAssertEqual(store.mascotProgress(config: config).milliseconds, 0)
        store.setActiveSpace(isPrivate: false)
        store.clearWatchHistory()
        store.loadFromDisk()
        XCTAssertEqual(store.mascotProgress(config: config).selected, ids[1])
        XCTAssertEqual(store.mascotProgress(config: config).milliseconds, 60_000)
        XCTAssertEqual(store.mascotProgress(config: config).episodes, 1)
    }
}
