<template>
  <div class="products-page">
    <!-- 筛选区域 -->
    <el-card class="filter-card" shadow="never">
      <el-form :model="filterForm" inline class="filter-form">
        <el-form-item label="关键词" class="ff-keyword">
          <el-input v-model="filterForm.keyword" placeholder="商品标题" clearable @keyup.enter="onSearch" />
        </el-form-item>
        <el-form-item label="平台" class="ff-platform">
          <el-select v-model="filterForm.platform" placeholder="全部平台" clearable>
            <el-option label="淘宝" value="taobao" />
            <el-option label="京东" value="jingdong" />
            <el-option label="拼多多" value="pinduoduo" />
            <el-option label="苏宁" value="suning" />
          </el-select>
        </el-form-item>
        <el-form-item label="分类" class="ff-category">
          <el-cascader
            v-model="filterForm.categoryId"
            :options="categoryOptions"
            :props="{ value: 'value', label: 'label', children: 'children', checkStrictly: true }"
            placeholder="选择分类"
            clearable
            style="width: 220px"
          />
        </el-form-item>
        <el-form-item label="价格状态" class="ff-price-status">
          <el-select v-model="filterForm.hasPrice" placeholder="全部" clearable>
            <el-option label="有价格" :value="true" />
            <el-option label="无价格" :value="false" />
          </el-select>
        </el-form-item>
        <el-form-item label="排序" class="ff-sort">
          <div class="sort-group">
            <el-select v-model="filterForm.sortField" @change="onSearch">
              <el-option label="更新时间" value="created_at" />
              <el-option label="价格" value="price" />
              <el-option label="标题" value="title" />
            </el-select>
            <el-select v-model="filterForm.sortOrder" @change="onSearch">
              <el-option label="降序" value="desc" />
              <el-option label="升序" value="asc" />
            </el-select>
          </div>
        </el-form-item>
        <el-form-item class="ff-actions">
          <div class="action-group">
            <el-button type="primary" @click="onSearch" :loading="loading">查询</el-button>
            <el-button @click="onReset">重置</el-button>
          </div>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 表格区域 -->
    <el-card shadow="never">
      <div v-if="errorState" class="error-state">
        <el-result icon="error" title="加载失败" sub-title="商品列表加载失败，请检查网络后重试">
          <template #extra>
            <el-button type="primary" @click="loadProducts">重新加载</el-button>
          </template>
        </el-result>
      </div>

      <div v-else-if="!loading && products.length === 0 && hasSearched" class="empty-state">
        <el-empty description="未找到商品">
          <template #image>
            <el-icon :size="60"><Search /></el-icon>
          </template>
          <p class="empty-text">未找到符合条件的商品</p>
          <el-button @click="onReset">清空筛选条件</el-button>
        </el-empty>
      </div>

      <el-table v-else :data="products" v-loading="loading" stripe>
        <el-table-column type="index" width="50" />
        <el-table-column label="缩略图" width="80">
          <template #default="{ row }">
            <el-image :src="row.main_image" fit="cover" style="width: 50px; height: 50px; border-radius: 4px" />
          </template>
        </el-table-column>
        <el-table-column label="标题" min-width="200">
          <template #default="{ row }">
            <router-link :to="{ name: 'ProductDetail', params: { id: row.id }, query: { keyword: (row.title || '').slice(0, 16) } }" class="product-title-link">
              <div class="product-title">{{ row.title }}</div>
            </router-link>
            <div class="product-platform">
              <el-tag size="small" :type="getPlatformType(row.platform)">{{ platformLabel(row.platform) }}</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="当前价" width="120">
          <template #default="{ row }">
            <span class="product-price" v-if="row.price">{{ formatPrice(row.price) }}</span>
            <span class="no-price" v-else>--</span>
          </template>
        </el-table-column>
        <el-table-column label="分类" width="150">
          <template #default="{ row }">
            <div v-if="row.categories && row.categories.length">
              <el-tag v-for="cat in row.categories" :key="cat.id" size="small" class="category-tag">
                {{ cat.name }}
              </el-tag>
            </div>
            <span class="no-category" v-else>未分类</span>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" width="160">
          <template #default="{ row }">
            {{ formatDateTime(row.updated_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" size="small" @click="onEditCategory(row)">修改分类</el-button>
            <el-button type="danger" size="small" @click="onDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div v-if="!errorState && products.length > 0" class="pagination-wrapper">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.pageSize"
          :page-sizes="[5, 10, 20, 50]"
          :total="pagination.total"
          layout="total, sizes, prev, pager, next"
          @size-change="onSizeChange"
          @current-change="onPageChange"
        />
      </div>
    </el-card>

    <!-- 修改分类弹窗 -->
    <el-dialog
      v-model="categoryDialog.visible"
      title="修改商品分类"
      width="400px"
    >
      <el-cascader
        v-model="categoryDialog.selectedCategory"
        :options="categoryOptions"
        :props="{ value: 'value', label: 'label', children: 'children', checkStrictly: true }"
        placeholder="选择新分类"
        style="width: 100%"
      />
      <template #footer>
        <el-button @click="categoryDialog.visible = false">取消</el-button>
        <el-button type="primary" @click="onSaveCategory" :loading="categoryDialog.loading">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import { adminApi } from '@/api'
import { formatDateTime, formatPrice } from '@/utils/formatters'

const PLATFORM_LABELS = {
  taobao: '淘宝',
  jingdong: '京东',
  pinduoduo: '拼多多',
  suning: '苏宁'
}

function platformLabel(platform) {
  return PLATFORM_LABELS[platform] || platform
}

// 筛选表单
const filterForm = reactive({
  keyword: '',
  platform: '',
  categoryId: null,
  hasPrice: null,
  sortField: 'created_at',
  sortOrder: 'desc'
})

// 分页
const pagination = reactive({
  page: 1,
  pageSize: 5,
  total: 0,
  totalPages: 0
})

// 数据
const products = ref([])
const loading = ref(false)
const categoryOptions = ref([])
const errorState = ref(false)
const hasSearched = ref(false)

// 分类弹窗
const categoryDialog = reactive({
  visible: false,
  loading: false,
  selectedCategory: null,
  currentProduct: null
})

// 加载商品列表
const loadProducts = async () => {
  hasSearched.value = true
  loading.value = true
  errorState.value = false
  try {
    const params = {
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: filterForm.keyword || undefined,
      platform: filterForm.platform || undefined,
      category_id: filterForm.categoryId?.[filterForm.categoryId.length - 1] || undefined,
      has_price: filterForm.hasPrice,
      sort_field: filterForm.sortField || undefined,
      sort_order: filterForm.sortOrder || undefined
    }
    const res = await adminApi.getProducts(params)
    products.value = res.items || []
    pagination.total = res.total || 0
    pagination.totalPages = res.total_pages || 0
  } catch (err) {
    errorState.value = true
    ElMessage.error('加载商品列表失败')
    console.error(err)
  } finally {
    loading.value = false
  }
}

// 加载分类树
const loadCategories = async () => {
  try {
    const res = await adminApi.getCategoriesTree()
    categoryOptions.value = res || []
  } catch (err) {
    console.error('加载分类失败', err)
  }
}

// 搜索
const onSearch = () => {
  pagination.page = 1
  loadProducts()
}

// 重置
const onReset = () => {
  filterForm.keyword = ''
  filterForm.platform = ''
  filterForm.categoryId = null
  filterForm.hasPrice = null
  filterForm.sortField = 'created_at'
  filterForm.sortOrder = 'desc'
  pagination.page = 1
  loadProducts()
}

// 分页变化
const onPageChange = (page) => {
  pagination.page = page
  loadProducts()
}

const onSizeChange = (size) => {
  pagination.pageSize = size
  pagination.page = 1
  loadProducts()
}

// 删除商品
const onDelete = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确定要删除商品 "${row.title.substring(0, 20)}..." 吗？此操作不可恢复。`,
      '确认删除',
      {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )
    await adminApi.deleteProduct(row.id)
    ElMessage.success('删除成功')
    loadProducts()
  } catch (err) {
    if (err !== 'cancel') {
      ElMessage.error('删除失败')
      console.error(err)
    }
  }
}

// 修改分类
const onEditCategory = (row) => {
  categoryDialog.currentProduct = row
  // 如果有分类，设置当前选中的分类
  if (row.categories && row.categories.length > 0) {
    // 找到分类路径（简化处理，只取第一个分类）
    categoryDialog.selectedCategory = findCategoryPath(row.categories[0].id)
  } else {
    categoryDialog.selectedCategory = null
  }
  categoryDialog.visible = true
}

// 查找分类路径（用于级联选择器回显）
const findCategoryPath = (categoryId, options = categoryOptions.value, path = []) => {
  for (const opt of options) {
    if (opt.value === categoryId) {
      return [...path, opt.value]
    }
    if (opt.children && opt.children.length > 0) {
      const result = findCategoryPath(categoryId, opt.children, [...path, opt.value])
      if (result) return result
    }
  }
  return null
}

// 保存分类
const onSaveCategory = async () => {
  if (!categoryDialog.currentProduct) return
  
  categoryDialog.loading = true
  try {
    const categoryId = categoryDialog.selectedCategory?.[categoryDialog.selectedCategory.length - 1] || null
    await adminApi.updateProductCategory(categoryDialog.currentProduct.id, categoryId)
    ElMessage.success('分类更新成功')
    categoryDialog.visible = false
    loadProducts()
  } catch (err) {
    ElMessage.error('更新失败')
    console.error(err)
  } finally {
    categoryDialog.loading = false
  }
}

// 平台标签类型
const getPlatformType = (platform) => {
  const map = {
    taobao: 'warning',
    jingdong: 'danger',
    pinduoduo: 'success',
    suning: 'primary'
  }
  return map[platform] || 'info'
}

onMounted(() => {
  loadProducts()
  loadCategories()
})
</script>

<style scoped>
.products-page {
  padding: 0;
  color: var(--text-primary);
}

.filter-card {
  margin-bottom: 16px;
}

.filter-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 8px 14px;
}

:deep(.filter-form .el-form-item) {
  margin-right: 0;
  margin-bottom: 8px;
}

:deep(.filter-form .el-form-item__label) {
  min-width: 56px;
}

.ff-keyword :deep(.el-input) {
  width: 220px;
}

.ff-platform :deep(.el-select),
.ff-price-status :deep(.el-select) {
  width: 110px;
}

.ff-sort .sort-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ff-sort .sort-group :deep(.el-select) {
  width: 104px;
}

.ff-actions .action-group {
  display: flex;
  align-items: center;
  gap: 8px;
}
.error-state {
  padding: 32px 0;
}
.empty-state {
  padding: 60px 0;
  text-align: center;
}
.empty-text {
  color: var(--text-secondary);
  margin-bottom: 16px;
}

.product-title {
  font-weight: 500;
  color: var(--text-primary);
  margin-bottom: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.product-title-link {
  text-decoration: none;
}

.product-title-link:hover .product-title {
  color: var(--primary-color);
}

.product-platform {
  margin-top: 4px;
}

.product-price {
  color: var(--accent-danger);
  font-weight: 600;
  font-size: 16px;
}

.no-price {
  color: var(--text-secondary);
}

.no-category {
  color: var(--text-secondary);
  font-size: 12px;
}

.category-tag {
  margin-right: 4px;
  margin-bottom: 2px;
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}

:deep(.el-card) {
  background: var(--bg-secondary);
  border-color: var(--border-color);
}

:deep(.el-form-item__label) {
  color: var(--text-secondary);
  font-weight: 500;
}

:deep(.el-input__wrapper),
:deep(.el-select .el-input__wrapper) {
  background: var(--bg-primary);
  box-shadow: 0 0 0 1px var(--border-color) inset;
}

:deep(.el-table) {
  background: var(--card-bg);
  --el-table-bg-color: var(--card-bg);
  --el-table-tr-bg-color: var(--card-bg);
  --el-table-row-hover-bg-color: var(--bg-tertiary);
  --el-table-current-row-bg-color: var(--bg-tertiary);
  --el-table-text-color: var(--text-primary);
  --el-table-header-text-color: var(--text-secondary);
  --el-table-header-bg-color: var(--bg-tertiary);
  --el-table-border-color: var(--border-color);
}

:deep(.el-table .cell) {
  color: var(--text-primary);
  opacity: 1;
}

:deep(.el-table__inner-wrapper::before) {
  display: none;
}

:deep(.el-table th),
:deep(.el-table td) {
  background: var(--card-bg);
  color: var(--text-primary);
  border-bottom-color: var(--border-color);
}

:deep(.el-table--striped .el-table__body tr.el-table__row--striped td) {
  background: color-mix(in srgb, var(--bg-tertiary) 65%, var(--card-bg));
}

:deep(.el-dialog) {
  background: var(--bg-secondary);
}

:deep(.el-dialog__title) {
  color: var(--text-primary);
}

:deep(.el-pagination) {
  color: var(--text-secondary);
}

:deep(.el-pagination .el-pager li) {
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  color: var(--text-primary);
}

:deep(.el-pagination .el-pager li.is-active) {
  color: var(--text-on-primary);
  background: var(--primary-color);
  border-color: var(--primary-color);
}

:global(body.light-mode) :deep(.el-table--striped .el-table__body tr.el-table__row--striped td) {
  background: color-mix(in srgb, var(--bg-tertiary) 70%, #ffffff);
}

:global(body.light-mode) :deep(.el-table th) {
  color: #334155;
  font-weight: 600;
  background: #f8fafc;
}
:global(body.light-mode) :deep(.el-form-item__label) {
  color: #334155;
}
:global(body.light-mode) :deep(.el-input__inner),
:global(body.light-mode) :deep(.el-select__selected-item) {
  color: #0f172a;
}
:global(body.light-mode) :deep(.el-card) {
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
}
:global(body.light-mode) .product-title {
  color: #1e293b;
}
:global(body.light-mode) .no-price,
:global(body.light-mode) .no-category {
  color: #64748b;
}
</style>
