#pragma once
// 补充对照：Python with connection 管事务，finally: close 管连接。
// C++ 分成 Database、Statement、Transaction 三个 RAII 对象。
#include "contracts.hpp"
#include <sqlite3.h>
#include <memory>

namespace learning {
class Statement {
    sqlite3* db_;
    sqlite3_stmt* stmt_ = nullptr;
public:
    Statement(sqlite3* db, const std::string& sql) : db_(db) {
        if (sqlite3_prepare_v2(db_, sql.c_str(), -1, &stmt_, nullptr) != SQLITE_OK)
            throw StorageError(sqlite3_errmsg(db_));
    }
    ~Statement() { sqlite3_finalize(stmt_); }
    Statement(const Statement&) = delete; // 资源只能有一个所有者，避免重复 finalize。
    Statement& operator=(const Statement&) = delete;
    Statement& bind(int index, const std::string& value) {
        if (sqlite3_bind_text(stmt_, index, value.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK)
            throw StorageError(sqlite3_errmsg(db_));
        return *this;
    }
    Statement& bind_null(int index) {
        if (sqlite3_bind_null(stmt_, index) != SQLITE_OK) throw StorageError(sqlite3_errmsg(db_));
        return *this;
    }
    bool step() { // SELECT 有一行时返回 true；INSERT/UPDATE/DELETE 正常完成返回 false。
        int rc = sqlite3_step(stmt_);
        if (rc == SQLITE_ROW) return true;
        if (rc == SQLITE_DONE) return false;
        if ((rc & 0xff) == SQLITE_CONSTRAINT) throw std::invalid_argument("SQLite 约束冲突");
        throw StorageError(sqlite3_errmsg(db_));
    }
    std::string string(int column) const {
        auto data = sqlite3_column_text(stmt_, column);
        return data ? reinterpret_cast<const char*>(data) : "";
    }
    int integer(int column) const { return sqlite3_column_int(stmt_, column); }
};

class Database {
    sqlite3* handle_ = nullptr;
public:
    explicit Database(const fs::path& path, bool readonly = false) {
        const int flags = readonly ? SQLITE_OPEN_READONLY : SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE;
        if (sqlite3_open_v2(path.u8string().c_str(), &handle_, flags, nullptr) != SQLITE_OK) {
            std::string message = handle_ ? sqlite3_errmsg(handle_) : "打开 SQLite 失败";
            if (handle_) sqlite3_close(handle_);
            throw StorageError(message);
        }
        sqlite3_busy_timeout(handle_, 10000);
        char* error = nullptr;
        if (sqlite3_exec(handle_, "PRAGMA foreign_keys=ON", nullptr, nullptr, &error) != SQLITE_OK) {
            std::string message = error ? error : "设置外键失败";
            sqlite3_free(error); sqlite3_close(handle_); throw StorageError(message);
        }
    }
    ~Database() { sqlite3_close(handle_); }
    Database(const Database&) = delete;
    Database& operator=(const Database&) = delete;
    Statement prepare(const std::string& sql) { return Statement(handle_, sql); }
    void exec(const std::string& sql) {
        char* error = nullptr;
        if (sqlite3_exec(handle_, sql.c_str(), nullptr, nullptr, &error) != SQLITE_OK) {
            std::string message = error ? error : "执行 SQL 失败";
            sqlite3_free(error); throw StorageError(message);
        }
    }
    int changes() const { return sqlite3_changes(handle_); }
};

class Transaction {
    Database& db_;
    bool committed_ = false;
public:
    explicit Transaction(Database& db) : db_(db) { db_.exec("BEGIN"); }
    void commit() { db_.exec("COMMIT"); committed_ = true; }
    ~Transaction() {
        if (!committed_) { try { db_.exec("ROLLBACK"); } catch (...) {} }
        // 析构期间不再向外抛异常；正常路径必须显式 commit。
    }
    Transaction(const Transaction&) = delete;
    Transaction& operator=(const Transaction&) = delete;
};
} // namespace learning
