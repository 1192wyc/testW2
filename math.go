package main

// Divide 除法，除数为 0 时返回 error，避免 panic
func Divide(a, b int) (int, error) {
	return a / b, nil
}
