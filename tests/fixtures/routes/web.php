<?php

use Illuminate\Support\Facades\Route;
use App\Http\Controllers\PostController;
use App\Http\Controllers\CommentController;
use App\Http\Controllers\UserController;
use App\Http\Controllers\Admin\DashboardController;

/*
|--------------------------------------------------------------------------
| Web Routes - FIXTURE FILE (test purposes only)
|--------------------------------------------------------------------------
| Covers:
|   - Array-style controller reference [Controller::class, 'method']
|   - Named routes (->name())
|   - Middleware (->middleware())
|   - Route groups with prefix + middleware
|   - Closure route (should be logged as UNRESOLVED)
|   - Resource routes
*/

// --- Basic CRUD routes ---
Route::get('/posts', [PostController::class, 'index'])->name('posts.index');
Route::get('/posts/create', [PostController::class, 'create'])->name('posts.create');
Route::post('/posts', [PostController::class, 'store'])->name('posts.store');
Route::get('/posts/{post}', [PostController::class, 'show'])->name('posts.show');
Route::get('/posts/{post}/edit', [PostController::class, 'edit'])->name('posts.edit');
Route::put('/posts/{post}', [PostController::class, 'update'])->name('posts.update');
Route::delete('/posts/{post}', [PostController::class, 'destroy'])->name('posts.destroy');

// --- Nested resource: comments belong to posts ---
Route::get('/posts/{post}/comments', [CommentController::class, 'index'])->name('comments.index');
Route::post('/posts/{post}/comments', [CommentController::class, 'store'])->name('comments.store');
Route::delete('/posts/{post}/comments/{comment}', [CommentController::class, 'destroy'])->name('comments.destroy');

// --- Route with middleware ---
Route::get('/profile', [UserController::class, 'show'])
    ->middleware(['auth'])
    ->name('profile.show');

Route::put('/profile', [UserController::class, 'update'])
    ->middleware(['auth', 'verified'])
    ->name('profile.update');

// --- Route group: admin prefix + middleware ---
Route::prefix('admin')->middleware(['auth', 'admin'])->group(function () {
    Route::get('/dashboard', [DashboardController::class, 'index'])->name('admin.dashboard');
    Route::get('/users', [DashboardController::class, 'users'])->name('admin.users');
});

// --- Invokable controller: Route::get('/', IndexController::class) ---
Route::get('/about', UserController::class)->name('about');

// --- Closure route: should be logged as UNRESOLVED (known limitation) ---
Route::get('/health', function () {
    return response()->json(['status' => 'ok']);
})->name('health.check');

// --- Route with string controller (legacy style — should be logged as UNRESOLVED) ---
// Route::get('/legacy', 'LegacyController@index');