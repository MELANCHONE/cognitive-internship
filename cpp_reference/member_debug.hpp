#pragma once
// 教学对照：member_debug.py。只声明一个独立 Qt 页面，不替换 app.py。
#include "integration.hpp"
#include <QWidget>
namespace learning { QWidget* make_member_debug(MemberStore& store, Integration& integration); }
