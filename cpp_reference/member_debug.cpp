#include "member_debug.hpp"
#include <QCheckBox>
#include <QComboBox>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPushButton>
#include <QSignalBlocker>
#include <QTableWidget>
#include <QTabWidget>
#include <QTextEdit>
#include <QVBoxLayout>

namespace learning {
static QString q(const std::string& s) { return QString::fromUtf8(s.c_str()); }
static std::string utf8(const QString& s) { return s.toUtf8().toStdString(); }

class MemberDebug final : public QWidget {
    MemberStore& store_;
    Integration& integration_;
    QLineEdit *id_, *name_, *search_, *new_name_;
    QComboBox *edit_, *mode_, *filter_, *template_;
    QCheckBox *confirm_member_, *confirm_template_;
    QTableWidget *members_, *templates_;
    QTextEdit *metadata_, *report_;
    QLabel* statistics_;
    std::vector<TemplateRecord> records_;

    void guarded(const std::function<void()>& action) {
        try { action(); }
        catch (const std::exception& e) { QMessageBox::critical(this, "操作未完成", q(e.what())); }
    }
    void finish(const QString& message) { // 对照 _finish：Qt 不需要 st.rerun。
        refresh();
        QMessageBox::information(this, "操作结果", message);
    }
    void refresh_templates() {
        auto mode = mode_->currentIndex() == 0 ? Modality::Face : Modality::Fingerprint;
        auto selected = utf8(filter_->currentData().toString());
        records_ = store_.list_templates(mode, selected.empty() ? std::nullopt : std::optional<std::string>(selected));
        QSignalBlocker blocker(template_);
        template_->clear();
        templates_->setRowCount(static_cast<int>(records_.size()));
        for (std::size_t row = 0; row < records_.size(); ++row) {
            const auto& r = records_[row];
            template_->addItem(q(r.template_id), q(r.template_id));
            std::vector<std::string> columns{r.template_id, r.member_id, r.name,
                r.template_path.u8string(), r.source_image_path.u8string()};
            for (int column = 0; column < 5; ++column)
                templates_->setItem(static_cast<int>(row), column, new QTableWidgetItem(q(columns[column])));
        }
        show_metadata();
        confirm_template_->setChecked(false);
    }
    void show_metadata() {
        auto index = template_->currentIndex();
        metadata_->setPlainText(index >= 0 && index < static_cast<int>(records_.size()) ? q(records_[index].metadata.dump(2)) : "暂无模板");
    }
    void refresh() {
        store_.init_db();
        statistics_->setText(q(store_.get_statistics().dump()));
        auto all = store_.list_members();
        { QSignalBlocker first(edit_), second(filter_);
          edit_->clear(); filter_->clear(); filter_->addItem("全部成员", QString());
          for (const auto& member : all) {
              auto label = q(member.member_id + " · " + member.name);
              edit_->addItem(label, q(member.member_id)); filter_->addItem(label, q(member.member_id));
          } }
        auto filtered = store_.list_members(utf8(search_->text()));
        members_->setRowCount(static_cast<int>(filtered.size()));
        for (std::size_t row = 0; row < filtered.size(); ++row) {
            members_->setItem(static_cast<int>(row), 0, new QTableWidgetItem(q(filtered[row].member_id)));
            members_->setItem(static_cast<int>(row), 1, new QTableWidgetItem(q(filtered[row].name)));
        }
        if (!all.empty()) new_name_->setText(q(all.front().name));
        confirm_member_->setChecked(false);
        refresh_templates();
    }
public:
    MemberDebug(MemberStore& store, Integration& integration) : store_(store), integration_(integration) {
        auto root = new QVBoxLayout(this);
        root->addWidget(new QLabel("教学成员管理页：只连接调用方明确传入的学习沙盒", this));
        statistics_ = new QLabel(this); root->addWidget(statistics_);
        auto tabs = new QTabWidget(this); root->addWidget(tabs);
        auto member_tab = new QWidget(tabs), template_tab = new QWidget(tabs), check_tab = new QWidget(tabs);
        tabs->addTab(member_tab, "成员资料"); tabs->addTab(template_tab, "模板索引"); tabs->addTab(check_tab, "联调检查");

        auto form = new QFormLayout(member_tab);
        id_ = new QLineEdit; name_ = new QLineEdit;
        form->addRow("成员编号", id_); form->addRow("姓名", name_);
        auto create = new QPushButton("创建成员"); form->addRow(create);
        search_ = new QLineEdit; form->addRow("按编号或姓名搜索", search_);
        members_ = new QTableWidget(0, 2); members_->setHorizontalHeaderLabels({"编号", "姓名"}); form->addRow(members_);
        edit_ = new QComboBox; new_name_ = new QLineEdit;
        form->addRow("选择要维护的成员", edit_); form->addRow("修改姓名", new_name_);
        auto rename = new QPushButton("保存姓名"); form->addRow(rename);
        confirm_member_ = new QCheckBox("确认删除成员及索引，保留文件"); form->addRow(confirm_member_);
        auto remove_member = new QPushButton("删除成员"); remove_member->setEnabled(false); form->addRow(remove_member);

        auto tf = new QFormLayout(template_tab);
        mode_ = new QComboBox; mode_->addItems({"face", "fingerprint"}); filter_ = new QComboBox;
        tf->addRow("模板类型", mode_); tf->addRow("按成员筛选", filter_);
        templates_ = new QTableWidget(0, 5); templates_->setHorizontalHeaderLabels({"模板编号", "成员编号", "姓名", "特征路径", "源图路径"});
        tf->addRow(templates_); template_ = new QComboBox; tf->addRow("模板", template_);
        metadata_ = new QTextEdit; metadata_->setReadOnly(true); tf->addRow(metadata_);
        confirm_template_ = new QCheckBox("确认移除索引，保留文件"); tf->addRow(confirm_template_);
        auto remove_template = new QPushButton("移除模板索引"); remove_template->setEnabled(false); tf->addRow(remove_template);

        auto checks = new QVBoxLayout(check_tab);
        auto sources = new QLabel(q(integration_.get_algorithm_status().dump(2))); checks->addWidget(sources);
        auto inspect = new QPushButton("运行数据完整性检查"); checks->addWidget(inspect);
        report_ = new QTextEdit; report_->setReadOnly(true); checks->addWidget(report_);

        // 信号连接与 lambda 对应 Python 的按钮事件、format_func 和状态更新。
        connect(create, &QPushButton::clicked, this, [this] { guarded([this] {
            store_.create_member(utf8(id_->text()), utf8(name_->text())); finish("成员创建成功"); }); });
        connect(rename, &QPushButton::clicked, this, [this] { guarded([this] {
            store_.update_member(utf8(edit_->currentData().toString()), utf8(new_name_->text())); finish("姓名已更新"); }); });
        connect(confirm_member_, &QCheckBox::toggled, remove_member, &QPushButton::setEnabled);
        connect(remove_member, &QPushButton::clicked, this, [this] { guarded([this] {
            if (confirm_member_->isChecked()) {
                store_.delete_member(utf8(edit_->currentData().toString()), /*cascade=*/true); finish("成员及索引已删除");
            } }); });
        connect(search_, &QLineEdit::textChanged, this, [this] { guarded([this] { refresh(); }); });
        connect(edit_, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this] { guarded([this] {
            auto member = store_.get_member(utf8(edit_->currentData().toString()));
            if (member) new_name_->setText(q(member->name)); confirm_member_->setChecked(false); }); });
        auto filter_changed = [this] { guarded([this] { refresh_templates(); }); };
        connect(mode_, QOverload<int>::of(&QComboBox::currentIndexChanged), this, filter_changed);
        connect(filter_, QOverload<int>::of(&QComboBox::currentIndexChanged), this, filter_changed);
        connect(template_, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this] { show_metadata(); });
        connect(confirm_template_, &QCheckBox::toggled, remove_template, &QPushButton::setEnabled);
        connect(remove_template, &QPushButton::clicked, this, [this] { guarded([this] {
            if (confirm_template_->isChecked()) {
                store_.delete_template(utf8(template_->currentData().toString())); finish("模板索引已移除");
            } }); });
        connect(inspect, &QPushButton::clicked, this, [this] { guarded([this] { report_->setPlainText(q(store_.check_integrity().dump(2))); }); });
        guarded([this] { refresh(); });
    }
};
QWidget* make_member_debug(MemberStore& store, Integration& integration) {
    // 没有 QApplication::exec() 或全局 main；这里只给出页面的教学实现。
    return new MemberDebug(store, integration);
}
} // namespace learning
